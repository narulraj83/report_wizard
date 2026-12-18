"""Exports (Excel/PDF/CSV, sync + background) and scheduled execution."""
from __future__ import annotations

import csv
import io
import time
from datetime import datetime, timedelta

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from app.core.config import settings
from app.models import ReportExecutionLog, ReportMaster, ReportSchedule
from app.services import export_service
from app.services.scheduler_service import claim, compute_next_run, poll_due_schedules
from app.tests.conftest import cfg, cond


def _wait(client, h, export_id, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        st = client.get(f"/api/v1/exports/{export_id}", headers=h).json()
        if st["status"] in ("COMPLETED", "FAILED"):
            return st
        time.sleep(0.2)
    raise AssertionError("export did not finish")


def _template_id(client, h, name):
    t = client.get("/api/v1/reports?scope=templates&page_size=50", headers=h).json()
    return next(x["id"] for x in t["items"] if x["name"] == name)


def test_excel_export_grouped(client, admin_h):
    rid = _template_id(client, admin_h, "Statutory Violation Report")
    r = client.post(f"/api/v1/reports/{rid}/export", json={"format": "xlsx"}, headers=admin_h)
    assert r.status_code == 202
    st = _wait(client, admin_h, r.json()["id"])
    assert st["status"] == "COMPLETED", st
    f = client.get(st["download_url"], headers=admin_h)
    assert f.status_code == 200
    ws = load_workbook(io.BytesIO(f.content)).active
    values = [[c.value for c in row] for row in ws.iter_rows()]
    assert values[0][0] == "Statutory Violation Report"
    assert any(str(v[0] or "").startswith("Filters:") for v in values[:5])
    flat = [str(v[0] or "") for v in values]
    assert any(x.startswith("Contractor:") for x in flat)  # group header
    assert any(x.startswith("Subtotal") for x in flat)
    assert flat[-1].startswith("Grand Total")
    assert ws["A6"].font.bold


def test_pdf_export(client, admin_h):
    rid = _template_id(client, admin_h, "Contractor Licence Expiry")
    st = _wait(client, admin_h, client.post(f"/api/v1/reports/{rid}/export", json={"format": "pdf"}, headers=admin_h).json()["id"])
    f = client.get(st["download_url"], headers=admin_h)
    assert f.content[:4] == b"%PDF" and f.headers["content-type"] == "application/pdf"


def test_csv_export_utf8_and_column_order(client, admin_h):
    body = {"config": cfg("contractor", ["contractor_code", "contractor_name", "address"]), "format": "csv", "title": "Vendors"}
    st = _wait(client, admin_h, client.post("/api/v1/reports/export", json=body, headers=admin_h).json()["id"])
    raw = client.get(st["download_url"], headers=admin_h).content
    assert raw.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM for Excel
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    assert rows[0] == ["Contractor Code", "Contractor Name", "Address"]
    assert len(rows) == 15 and any("," in r[2] for r in rows[1:])  # commas inside values quoted correctly


def test_background_chunked_export(client, admin_h, monkeypatch):
    monkeypatch.setattr(settings, "EXPORT_CHUNK_SIZE", 500)
    config = cfg("attendance", ["employee_code", "shift_date", "overtime_hours"], [cond("shift_date", "gte", "@today-10")],
                 report_type="GROUPED", group_by=["contractor_name"], aggregations=[{"field": "overtime_hours", "function": "SUM"}])
    r = client.post("/api/v1/reports/export", json={"config": config, "format": "xlsx"}, headers=admin_h).json()
    st = _wait(client, admin_h, r["id"], timeout=60)
    assert st["status"] == "COMPLETED" and st["row_count"] > 500
    ws = load_workbook(io.BytesIO(client.get(st["download_url"], headers=admin_h).content)).active
    data_rows = [row for row in ws.iter_rows(min_row=7, values_only=True)
                 if row[0] and not str(row[0]).startswith(("Contractor:", "Subtotal", "Grand"))]
    assert len(data_rows) == st["row_count"]


def test_export_isolated_per_user(client, admin_h, manager_h):
    body = {"config": cfg("employee", ["employee_code"]), "format": "csv"}
    st = _wait(client, admin_h, client.post("/api/v1/reports/export", json=body, headers=admin_h).json()["id"])
    assert client.get(st["download_url"], headers=manager_h).status_code == 404


def test_unsupported_format(client, admin_h):
    r = client.post("/api/v1/reports/export", json={"config": cfg("employee", ["employee_code"]), "format": "exe"},
                    headers=admin_h)
    assert r.status_code == 422


# ------------------------------------------------------------------ scheduler
@pytest.mark.parametrize("freq,extra,check", [
    ("DAILY", {}, lambda d, now: d > now and (d.hour, d.minute) == (8, 0)),
    ("WEEKLY", {"day_of_week": 2}, lambda d, now: d.weekday() == 2),
    ("MONTHLY", {"day_of_month": 5}, lambda d, now: d.day == 5),
    ("MONTHLY", {"day_of_month": 31}, lambda d, now: (d + timedelta(days=1)).day == 1),
    ("CUSTOM", {"cron_expression": "30 6 * * mon-fri"}, lambda d, now: d.weekday() < 5 and (d.hour, d.minute) == (6, 30)),
])
def test_next_run(freq, extra, check):
    s = ReportSchedule(frequency=freq, time_of_day="08:00", **extra)
    now = datetime(2026, 12, 18, 9, 0)
    nxt = compute_next_run(s, now)
    assert nxt > now and check(nxt, now)


def test_schedule_api_and_execution(client, admin_h, db):
    rid = _template_id(client, admin_h, "Work Order Expiry Report")
    bad = client.post(f"/api/v1/reports/{rid}/schedule", json={"frequency": "DAILY", "recipients": ["not-an-email"]},
                      headers=admin_h)
    assert bad.status_code == 422
    r = client.post(f"/api/v1/reports/{rid}/schedule",
                    json={"frequency": "WEEKLY", "day_of_week": 4, "time_of_day": "07:30", "export_format": "csv",
                          "recipients": ["ops@clms.local"]}, headers=admin_h)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert r.json()["description"] == "Every Friday at 07:30"
    assert any(s["id"] == sid for s in client.get("/api/v1/reports/schedules", headers=admin_h).json())
    u = client.put(f"/api/v1/reports/schedules/{sid}", json={"frequency": "DAILY", "time_of_day": "06:00"}, headers=admin_h)
    assert u.json()["description"] == "Every day at 06:00"

    # make it due and poll twice: it must run exactly once
    s = db.get(ReportSchedule, sid)
    due = datetime.now() - timedelta(minutes=1)
    s.next_run_at = due
    db.commit()
    before = len(list(settings.outbox_dir.glob("*.eml")))
    n1 = poll_due_schedules()
    n2 = poll_due_schedules()
    assert n1 >= 1 and n2 == 0
    db.expire_all()
    s = db.get(ReportSchedule, sid)
    assert s.last_status == "SUCCESS" and s.next_run_at > datetime.now() and s.lock_token is None
    logs = db.scalars(select(ReportExecutionLog).where(ReportExecutionLog.schedule_id == sid)).all()
    assert len(logs) == 1 and logs[0].status == "SUCCESS" and logs[0].execution_type == "SCHEDULED"
    assert len(list(settings.outbox_dir.glob("*.eml"))) == before + 1
    assert client.delete(f"/api/v1/reports/schedules/{sid}", headers=admin_h).status_code == 204


def test_claim_prevents_duplicates(db):
    s = db.scalars(select(ReportSchedule)).first()
    now = datetime.now()
    s.next_run_at = now
    s.lock_token = None
    db.commit()
    first = claim(db, s.id, s.next_run_at, now)
    second = claim(db, s.id, s.next_run_at, now)
    assert first and second is None
    s.lock_token = None
    db.commit()


def test_failed_schedule_retries(db):
    from app.core.security import build_current_user  # noqa: F401
    from app.services.scheduler_service import execute_schedule

    rep = db.scalars(select(ReportMaster).where(ReportMaster.is_template.is_(True))).first()
    s = ReportSchedule(report_id=rep.id, owner_id=rep.owner_id, name="broken", frequency="DAILY", time_of_day="05:00",
                       export_format="pdf", recipients=["x@y.zz"], max_retries=1, next_run_at=datetime.now())
    db.add(s)
    db.commit()
    orig = export_service.generate_file
    try:
        export_service.generate_file = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disk full"))
        r1 = execute_schedule(db, s)
        assert r1["status"] == "FAILED" and s.last_status == "RETRYING" and s.retry_count == 1
        r2 = execute_schedule(db, s)
        assert r2["status"] == "FAILED" and s.last_status == "FAILED" and s.retry_count == 0
        assert s.next_run_at > datetime.now() + timedelta(hours=1) or s.next_run_at.hour == 5
    finally:
        export_service.generate_file = orig
