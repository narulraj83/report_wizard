"""Schedule management and execution history (registered before /reports/{report_id})."""
from __future__ import annotations

import threading
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.core.security import CurrentUser, Perm, get_current_user, require
from app.models.report import ReportExecutionLog, ReportMaster, ReportSchedule
from app.models.user import AppUser
from app.schemas.api import ScheduleUpdate
from app.services.scheduler_service import claim, compute_next_run, describe_schedule, execute_schedule

router = APIRouter(prefix="/reports", tags=["Scheduling & History"])


def schedule_out(s: ReportSchedule) -> dict:
    return {
        "id": s.id, "report_id": s.report_id, "report_name": s.report.name if s.report else None, "name": s.name,
        "frequency": s.frequency, "time_of_day": s.time_of_day, "day_of_week": s.day_of_week,
        "day_of_month": s.day_of_month, "cron_expression": s.cron_expression, "export_format": s.export_format,
        "recipients": s.recipients or [], "parameters": s.parameters or {}, "is_active": s.is_active,
        "next_run_at": s.next_run_at, "last_run_at": s.last_run_at, "last_status": s.last_status,
        "retry_count": s.retry_count, "max_retries": s.max_retries, "owner_id": s.owner_id,
        "description": describe_schedule(s), "running": s.lock_token is not None,
    }


def _get_schedule(db: Session, schedule_id: int, user: CurrentUser) -> ReportSchedule:
    s = db.get(ReportSchedule, schedule_id)
    if s is None or (s.owner_id != user.id and not user.is_admin):
        raise HTTPException(status_code=404, detail="Schedule not found")
    return s


@router.get("/schedules")
def list_schedules(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    q = select(ReportSchedule).join(ReportMaster, ReportMaster.id == ReportSchedule.report_id).where(
        ReportMaster.is_active.is_(True))
    if not user.is_admin:
        q = q.where(ReportSchedule.owner_id == user.id)
    return [schedule_out(s) for s in db.scalars(q.order_by(ReportSchedule.next_run_at))]


@router.put("/schedules/{schedule_id}")
def update_schedule(schedule_id: int, body: ScheduleUpdate, user: CurrentUser = Depends(require(Perm.REPORT_SCHEDULE)),
                    db: Session = Depends(get_db)):
    s = _get_schedule(db, schedule_id, user)
    data = body.model_dump(exclude_unset=True)
    if "recipients" in data:
        import re

        bad = [e for e in data["recipients"] or [] if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", e)]
        if bad or not data["recipients"]:
            raise HTTPException(status_code=422, detail="Provide valid e-mail recipients")
    for k, v in data.items():
        setattr(s, k, v)
    try:
        s.next_run_at = compute_next_run(s, datetime.now()) if s.is_active else None
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    s.retry_count = 0
    s.modified_by = user.id
    db.commit()
    db.refresh(s)
    return schedule_out(s)


@router.delete("/schedules/{schedule_id}", status_code=204)
def delete_schedule(schedule_id: int, user: CurrentUser = Depends(require(Perm.REPORT_SCHEDULE)),
                    db: Session = Depends(get_db)):
    s = _get_schedule(db, schedule_id, user)
    db.delete(s)
    db.commit()
    return Response(status_code=204)


@router.post("/schedules/{schedule_id}/run", status_code=202)
def run_schedule_now(schedule_id: int, user: CurrentUser = Depends(require(Perm.REPORT_SCHEDULE)),
                     db: Session = Depends(get_db)):
    s = _get_schedule(db, schedule_id, user)
    if claim(db, s.id, None, datetime.now()) is None:
        raise HTTPException(status_code=409, detail="This schedule is already running")

    def _run(sid: int):
        sdb = SessionLocal()
        try:
            execute_schedule(sdb, sdb.get(ReportSchedule, sid), manual=True)
        finally:
            sdb.close()

    threading.Thread(target=_run, args=(s.id,), daemon=True).start()
    return {"status": "STARTED", "schedule_id": s.id}


@router.get("/execution-history")
def execution_history(page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200),
                      report_id: int | None = None, status: str | None = Query(None, pattern="^(SUCCESS|FAILED|RUNNING)$"),
                      execution_type: str | None = Query(None, pattern="^(PREVIEW|EXECUTE|EXPORT|SCHEDULED)$"),
                      user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    q = select(ReportExecutionLog)
    if not user.is_admin:
        q = q.where(ReportExecutionLog.user_id == user.id)
    if report_id:
        q = q.where(ReportExecutionLog.report_id == report_id)
    if status:
        q = q.where(ReportExecutionLog.status == status)
    if execution_type:
        q = q.where(ReportExecutionLog.execution_type == execution_type)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(ReportExecutionLog.started_at.desc(), ReportExecutionLog.id.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()
    names = {u.id: u.full_name for u in db.scalars(select(AppUser))}
    return {
        "total": total, "page": page, "page_size": page_size,
        "items": [{"id": e.id, "report_id": e.report_id, "report_name": e.report_name, "module_key": e.module_key,
                   "user": names.get(e.user_id), "execution_type": e.execution_type, "status": e.status,
                   "row_count": e.row_count, "duration_ms": e.duration_ms, "export_format": e.export_format,
                   "error_message": e.error_message, "started_at": e.started_at, "finished_at": e.finished_at,
                   "schedule_id": e.schedule_id, "attempt": e.attempt} for e in rows],
    }
