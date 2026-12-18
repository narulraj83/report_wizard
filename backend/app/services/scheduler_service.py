"""Scheduled report execution.

Design
------
* Schedules live in the database (report_schedule) - that table *is* the persistent job store.
* A single APScheduler interval job polls for due schedules every SCHEDULER_POLL_SECONDS.
* Each due schedule is claimed with an atomic conditional UPDATE (lock_token / next_run_at), so the
  same occurrence can never run twice - even with several API instances polling the same database.
* Failures are retried with back-off up to max_retries, then the schedule moves to its next slot.
"""
from __future__ import annotations

import logging
import smtplib
import uuid
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import Perm, build_current_user
from app.models.report import ReportMaster, ReportSchedule
from app.models.user import AppUser
from app.schemas.report_config import ReportConfig

log = logging.getLogger("clms.scheduler")
LOCK_STALE_AFTER = timedelta(minutes=30)
RETRY_BACKOFF = timedelta(minutes=5)

_scheduler: BackgroundScheduler | None = None


def _local_tz():
    return datetime.now().astimezone().tzinfo


def build_trigger(s: ReportSchedule) -> CronTrigger:
    tz = _local_tz()
    freq = (s.frequency or "DAILY").upper()
    if freq == "CUSTOM":
        if not s.cron_expression:
            raise ValueError("A cron expression is required for custom schedules")
        return CronTrigger.from_crontab(s.cron_expression, timezone=tz)
    try:
        hh, mm = (int(x) for x in (s.time_of_day or "08:00").split(":"))
    except ValueError:
        raise ValueError("Execution time must be in HH:MM format")
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise ValueError("Execution time must be in HH:MM format")
    if freq == "DAILY":
        return CronTrigger(hour=hh, minute=mm, timezone=tz)
    if freq == "WEEKLY":
        dow = s.day_of_week if s.day_of_week is not None else 0
        if not 0 <= dow <= 6:
            raise ValueError("Day of week must be between 0 (Monday) and 6 (Sunday)")
        return CronTrigger(day_of_week=dow, hour=hh, minute=mm, timezone=tz)
    if freq == "MONTHLY":
        dom = s.day_of_month or 1
        if not 1 <= dom <= 31:
            raise ValueError("Day of month must be between 1 and 31")
        return CronTrigger(day="last" if dom >= 29 else dom, hour=hh, minute=mm, timezone=tz)
    raise ValueError(f"Unsupported frequency '{s.frequency}'")


def compute_next_run(s: ReportSchedule, after: datetime) -> datetime | None:
    trig = build_trigger(s)
    tz = _local_tz()
    aware = after.replace(tzinfo=tz) if after.tzinfo is None else after
    nxt = trig.get_next_fire_time(None, aware + timedelta(seconds=1))
    return nxt.astimezone(tz).replace(tzinfo=None) if nxt else None


def describe_schedule(s: ReportSchedule) -> str:
    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    f = s.frequency.upper()
    if f == "DAILY":
        return f"Every day at {s.time_of_day}"
    if f == "WEEKLY":
        return f"Every {days[s.day_of_week or 0]} at {s.time_of_day}"
    if f == "MONTHLY":
        dom = s.day_of_month or 1
        return f"Monthly on {'the last day' if dom >= 29 else f'day {dom}'} at {s.time_of_day}"
    return f"Cron: {s.cron_expression}"


# --------------------------------------------------------------------------- e-mail
def send_email(recipients: list[str], subject: str, body: str, attachment: Path | None) -> str:
    msg = EmailMessage()
    msg["From"] = settings.SMTP_FROM
    msg["To"] = ", ".join(recipients)
    msg["Subject"] = subject
    msg.set_content(body)
    if attachment and attachment.exists():
        msg.add_attachment(attachment.read_bytes(), maintype="application", subtype="octet-stream",
                           filename=attachment.name)
    if settings.SMTP_HOST:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=30) as smtp:
            if settings.SMTP_USE_TLS:
                smtp.starttls()
            if settings.SMTP_USER:
                smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            smtp.send_message(msg)
        return "smtp"
    out = settings.outbox_dir / f"{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}.eml"
    out.write_bytes(bytes(msg))
    return str(out)


# --------------------------------------------------------------------------- execution
def claim(db: Session, schedule_id: int, expected_next: datetime | None, now: datetime) -> str | None:
    token = uuid.uuid4().hex
    conds = [ReportSchedule.id == schedule_id,
             or_(ReportSchedule.lock_token.is_(None), ReportSchedule.locked_at < now - LOCK_STALE_AFTER)]
    if expected_next is not None:
        conds.append(ReportSchedule.next_run_at == expected_next)
    res = db.execute(update(ReportSchedule).where(and_(*conds)).values(lock_token=token, locked_at=now))
    db.commit()
    return token if res.rowcount == 1 else None


def execute_schedule(db: Session, schedule: ReportSchedule, *, manual: bool = False) -> dict:
    """Run one schedule occurrence (caller must have claimed it). Returns a result dict."""
    from app.services.export_service import generate_file
    from app.services.report_service import log_execution

    started = datetime.now()
    report: ReportMaster | None = db.get(ReportMaster, schedule.report_id)
    attempt = (schedule.retry_count or 0) + 1
    try:
        if report is None or not report.is_active:
            raise RuntimeError("The scheduled report no longer exists")
        owner = db.get(AppUser, schedule.owner_id)
        if owner is None or not owner.is_active:
            raise RuntimeError("The schedule owner is inactive")
        user = build_current_user(db, owner)
        if not user.has(Perm.REPORT_EXECUTE):
            raise RuntimeError("The schedule owner is no longer allowed to execute reports")
        config = ReportConfig.model_validate(report.config_json)
        path, rows = generate_file(db, config, user, schedule.export_format, schedule.parameters or {},
                                   title=report.name, report_id=report.id)
        where = send_email(
            schedule.recipients or [], f"[CLMS] {report.name} - {started:%d %b %Y}",
            f"Dear user,\n\nPlease find attached the scheduled report '{report.name}' ({rows} rows).\n"
            f"Schedule: {describe_schedule(schedule)}\nGenerated: {started:%d %b %Y %H:%M}\n\n"
            "This is an automated message from the CLMS Dynamic Report Wizard.", path)
        log_execution(db, user_id=owner.id, execution_type="SCHEDULED", status="SUCCESS", report=report, config=config,
                      row_count=rows, duration_ms=int((datetime.now() - started).total_seconds() * 1000),
                      schedule_id=schedule.id, export_format=schedule.export_format, started_at=started, attempt=attempt)
        schedule.last_status = "SUCCESS"
        schedule.retry_count = 0
        result = {"status": "SUCCESS", "rows": rows, "file": path.name, "delivered_to": where}
    except Exception as exc:  # noqa: BLE001 - every failure must be logged and retried
        log.exception("Schedule %s failed", schedule.id)
        db.rollback()
        log_execution(db, user_id=schedule.owner_id, execution_type="SCHEDULED", status="FAILED", report=report,
                      error=str(exc), schedule_id=schedule.id, export_format=schedule.export_format,
                      started_at=started, attempt=attempt)
        result = {"status": "FAILED", "error": str(exc)}
        if not manual and (schedule.retry_count or 0) < (schedule.max_retries or 0):
            schedule.retry_count = (schedule.retry_count or 0) + 1
            schedule.last_status = "RETRYING"
            schedule.last_run_at = started
            schedule.next_run_at = datetime.now() + RETRY_BACKOFF * schedule.retry_count
            schedule.lock_token = None
            schedule.locked_at = None
            db.commit()
            return result
        schedule.last_status = "FAILED"
        schedule.retry_count = 0
    schedule.last_run_at = started
    if not manual:
        try:
            schedule.next_run_at = compute_next_run(schedule, datetime.now())
        except ValueError:
            schedule.is_active = False
    schedule.lock_token = None
    schedule.locked_at = None
    db.commit()
    return result


def poll_due_schedules(now: datetime | None = None) -> int:
    """Find and execute due schedules. Returns number executed by this instance."""
    now = now or datetime.now()
    executed = 0
    db = SessionLocal()
    try:
        due = db.execute(
            select(ReportSchedule.id, ReportSchedule.next_run_at).where(
                ReportSchedule.is_active.is_(True), ReportSchedule.next_run_at.is_not(None),
                ReportSchedule.next_run_at <= now)
        ).all()
        for sid, nxt in due:
            if claim(db, sid, nxt, now) is None:
                continue  # another worker took it
            s = db.get(ReportSchedule, sid)
            db.refresh(s)
            execute_schedule(db, s)
            executed += 1
    finally:
        db.close()
    return executed


def start_scheduler() -> None:
    global _scheduler
    if _scheduler is not None or not settings.SCHEDULER_ENABLED:
        return
    _scheduler = BackgroundScheduler(job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 120})
    _scheduler.add_job(poll_due_schedules, "interval", seconds=max(15, settings.SCHEDULER_POLL_SECONDS),
                       id="clms-report-poller", replace_existing=True)
    _scheduler.start()
    log.info("Report scheduler started (poll every %ss)", settings.SCHEDULER_POLL_SECONDS)


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
