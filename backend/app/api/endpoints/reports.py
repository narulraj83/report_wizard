from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import CurrentUser, Perm, get_current_user, require
from app.models.report import (
    ReportExecutionLog,
    ReportFavorite,
    ReportMaster,
    ReportSchedule,
    ReportUserPermission,
)
from app.models.user import AppUser
from app.schemas.api import (
    AdhocExportRequest,
    DuplicateRequest,
    ExportOut,
    ExportRequest,
    ReportCreate,
    ReportUpdate,
    ScheduleIn,
    ShareRequest,
)
from app.schemas.report_config import ExecuteRequest, ReportConfig, ReportResult, RunRequest, ValidationResult
from app.services import export_service, report_service
from app.services.query_builder import ReportValidationError
from app.services.scheduler_service import compute_next_run
from app.api.endpoints.schedules import schedule_out

router = APIRouter(prefix="/reports", tags=["Reports"])


def export_out(e) -> ExportOut:
    return ExportOut(id=e.id, status=e.status, export_format=e.export_format, file_name=e.file_name,
                     row_count=e.row_count, error_message=e.error_message, created_at=e.created_at,
                     completed_at=e.completed_at,
                     download_url=f"/api/v1/exports/{e.id}/download" if e.status == "COMPLETED" else None)


# ------------------------------------------------------------------ list / CRUD
@router.get("")
def list_reports(scope: str = Query("all", pattern="^(all|mine|shared|templates|favorites)$"),
                 search: str | None = Query(None, max_length=100), module: str | None = None,
                 category_id: int | None = None, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200),
                 user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    q = report_service.visible_reports_query(user)
    if scope == "mine":
        q = q.where(ReportMaster.owner_id == user.id, ReportMaster.is_template.is_(False))
    elif scope == "shared":
        shared_ids = select(ReportUserPermission.report_id).where(ReportUserPermission.user_id == user.id,
                                                                   ReportUserPermission.is_active.is_(True))
        q = q.where(ReportMaster.owner_id != user.id, ReportMaster.is_template.is_(False),
                    or_(ReportMaster.id.in_(shared_ids), ReportMaster.visibility == "PUBLIC"))
    elif scope == "templates":
        q = q.where(ReportMaster.is_template.is_(True))
    elif scope == "favorites":
        q = q.where(ReportMaster.id.in_(select(ReportFavorite.report_id).where(ReportFavorite.user_id == user.id)))
    if search:
        like = f"%{search.lower()}%"
        q = q.where(or_(func.lower(ReportMaster.name).like(like), func.lower(ReportMaster.description).like(like)))
    if module:
        mod = report_service.registry.get(db, module)
        q = q.where(ReportMaster.module_id == (mod.id if mod else -1))
    if category_id:
        q = q.where(ReportMaster.category_id == category_id)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(ReportMaster.modified_at.desc(), ReportMaster.id.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [report_service.serialize_report(db, r, user) for r in rows], "total": total, "page": page,
            "page_size": page_size}


@router.post("", status_code=201)
def create_report(body: ReportCreate, user: CurrentUser = Depends(require(Perm.REPORT_CREATE)),
                  db: Session = Depends(get_db)):
    module, _w = report_service.ensure_valid(db, body.config, user) if not body.is_draft else (
        report_service.get_module_or_error(db, body.config.module), [])
    if body.is_template and not user.is_admin:
        raise HTTPException(status_code=403, detail="Only administrators can publish templates")
    if body.visibility == "PUBLIC" and not user.has(Perm.REPORT_SHARE):
        raise HTTPException(status_code=403, detail="You are not allowed to publish reports")
    r = ReportMaster(name=body.name.strip(), description=body.description, category_id=body.category_id,
                     module_id=module.id, report_type=body.config.report_type, visibility=body.visibility,
                     owner_id=user.id, config_json=body.config.model_dump(mode="json"), is_template=body.is_template,
                     is_draft=body.is_draft, created_by=user.id, modified_by=user.id)
    db.add(r)
    db.flush()
    report_service.sync_mappings(db, r, body.config, module, user.id)
    db.commit()
    db.refresh(r)
    return report_service.serialize_report(db, r, user)


# ------------------------------------------------------------------ ad-hoc validation / preview / export
@router.post("/validate", response_model=ValidationResult)
def validate_report(body: RunRequest, user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return report_service.validate(db, body.config, user, body.parameters)


@router.post("/preview", response_model=ReportResult)
def preview(body: RunRequest, user: CurrentUser = Depends(require(Perm.REPORT_EXECUTE)), db: Session = Depends(get_db)):
    started = datetime.now()
    try:
        res = report_service.run_report(db, body.config, user, page=body.page, page_size=body.page_size,
                                        search=body.search, sort_override=body.sort_override, params=body.parameters)
    except ReportValidationError:
        raise
    report_service.log_execution(db, user_id=user.id, execution_type="PREVIEW", status="SUCCESS", config=body.config,
                                 row_count=res.total_rows, duration_ms=res.execution_ms, started_at=started)
    return res


@router.post("/export", response_model=ExportOut, status_code=202)
def export_adhoc(body: AdhocExportRequest, user: CurrentUser = Depends(require(Perm.REPORT_EXPORT)),
                 db: Session = Depends(get_db)):
    """Export an unsaved (wizard) configuration."""
    res = report_service.run_report(db, body.config, user, page=1, page_size=1, params=body.parameters)
    exp = export_service.create_export(db, body.config, user, body.format, body.parameters, title=body.title,
                                       report_id=None, total_rows=res.total_rows)
    return export_out(exp)


@router.get("/dashboard/stats")
def dashboard(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    visible = report_service.visible_reports_query(user).subquery()
    total = db.scalar(select(func.count()).select_from(visible))
    mine = db.scalar(select(func.count()).select_from(ReportMaster).where(
        ReportMaster.owner_id == user.id, ReportMaster.is_active.is_(True), ReportMaster.is_template.is_(False)))
    shared = db.scalar(select(func.count()).select_from(ReportUserPermission).join(
        ReportMaster, ReportMaster.id == ReportUserPermission.report_id).where(
        ReportUserPermission.user_id == user.id, ReportMaster.is_active.is_(True)))
    templates = db.scalar(select(func.count()).select_from(ReportMaster).where(
        ReportMaster.is_template.is_(True), ReportMaster.is_active.is_(True)))
    sq = select(ReportSchedule).where(ReportSchedule.is_active.is_(True))
    if not user.is_admin:
        sq = sq.where(ReportSchedule.owner_id == user.id)
    schedules = db.scalar(select(func.count()).select_from(sq.subquery()))
    recent_q = select(ReportExecutionLog).where(ReportExecutionLog.execution_type != "PREVIEW")
    if not user.is_admin:
        recent_q = recent_q.where(ReportExecutionLog.user_id == user.id)
    recent = db.scalars(recent_q.order_by(ReportExecutionLog.started_at.desc()).limit(8)).all()
    visible_ids = select(visible.c.id)
    most = db.execute(select(ReportMaster.id, ReportMaster.name, ReportMaster.execution_count, ReportMaster.last_executed_at)
                      .where(ReportMaster.id.in_(visible_ids), ReportMaster.execution_count > 0)
                      .order_by(ReportMaster.execution_count.desc()).limit(6)).all()
    trend_rows = db.execute(select(func.date(ReportExecutionLog.started_at), func.count())
                            .where(ReportExecutionLog.started_at >= func.date("now", "-13 days"))
                            .group_by(func.date(ReportExecutionLog.started_at))).all()
    by_module = db.execute(select(ReportExecutionLog.module_key, func.count()).where(
        ReportExecutionLog.module_key.is_not(None)).group_by(ReportExecutionLog.module_key)).all()
    return {
        "total_reports": total, "my_reports": mine, "shared_reports": shared, "templates": templates,
        "scheduled_reports": schedules,
        "recent_executions": [{"id": e.id, "report_id": e.report_id, "report_name": e.report_name,
                               "execution_type": e.execution_type, "status": e.status, "row_count": e.row_count,
                               "duration_ms": e.duration_ms, "started_at": e.started_at} for e in recent],
        "most_used": [{"id": r[0], "name": r[1], "execution_count": r[2], "last_executed_at": r[3]} for r in most],
        "execution_trend": [{"date": str(d), "count": c} for d, c in trend_rows],
        "executions_by_module": [{"module": m, "count": c} for m, c in by_module],
    }


# ------------------------------------------------------------------ single report
@router.get("/{report_id}")
def get_report(report_id: int, user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    r, acc = report_service.get_report_for(db, report_id, user)
    data = report_service.serialize_report(db, r, user, acc)
    if acc["can_share"]:
        data["shares"] = [{"user_id": p.user_id, "full_name": db.get(AppUser, p.user_id).full_name,
                           "can_view": p.can_view, "can_edit": p.can_edit, "can_execute": p.can_execute,
                           "can_export": p.can_export, "can_schedule": p.can_schedule}
                          for p in db.scalars(select(ReportUserPermission).where(
                              ReportUserPermission.report_id == r.id, ReportUserPermission.is_active.is_(True)))]
    return data


@router.put("/{report_id}")
def update_report(report_id: int, body: ReportUpdate, user: CurrentUser = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    r, acc = report_service.get_report_for(db, report_id, user, "can_edit")
    if body.is_template is not None and body.is_template != r.is_template and not user.is_admin:
        raise HTTPException(status_code=403, detail="Only administrators can change template status")
    if body.visibility and body.visibility != r.visibility and not acc["can_share"]:
        raise HTTPException(status_code=403, detail="You cannot change the visibility of this report")
    for k in ("name", "description", "category_id", "visibility", "is_template", "is_draft"):
        v = getattr(body, k)
        if v is not None:
            setattr(r, k, v.strip() if isinstance(v, str) and k == "name" else v)
    if body.config is not None:
        draft = body.is_draft if body.is_draft is not None else r.is_draft
        module = (report_service.ensure_valid(db, body.config, user)[0] if not draft
                  else report_service.get_module_or_error(db, body.config.module))
        r.config_json = body.config.model_dump(mode="json")
        r.module_id = module.id
        r.report_type = body.config.report_type
        r.version = (r.version or 1) + 1
        report_service.sync_mappings(db, r, body.config, module, user.id)
    r.modified_by = user.id
    r.modified_at = datetime.now()
    db.commit()
    db.refresh(r)
    return report_service.serialize_report(db, r, user)


@router.delete("/{report_id}", status_code=204)
def delete_report(report_id: int, user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    r, _acc = report_service.get_report_for(db, report_id, user, "can_delete")
    if r.is_template and not user.is_admin:
        raise HTTPException(status_code=403, detail="Only administrators can delete templates")
    r.is_active = False  # soft delete keeps execution history intact
    r.modified_by = user.id
    for s in db.scalars(select(ReportSchedule).where(ReportSchedule.report_id == r.id)):
        s.is_active = False
    db.commit()
    return Response(status_code=204)


@router.post("/{report_id}/duplicate", status_code=201)
def duplicate(report_id: int, body: DuplicateRequest, user: CurrentUser = Depends(require(Perm.REPORT_CREATE)),
              db: Session = Depends(get_db)):
    src, _acc = report_service.get_report_for(db, report_id, user)
    cfg = ReportConfig.model_validate(src.config_json)
    module = report_service.get_module_or_error(db, cfg.module)
    r = ReportMaster(name=(body.name or f"Copy of {src.name}")[:150], description=src.description,
                     category_id=src.category_id, module_id=src.module_id, report_type=src.report_type,
                     visibility="PRIVATE", owner_id=user.id, config_json=src.config_json, created_by=user.id,
                     modified_by=user.id)
    db.add(r)
    db.flush()
    report_service.sync_mappings(db, r, cfg, module, user.id)
    db.commit()
    db.refresh(r)
    return report_service.serialize_report(db, r, user)


@router.post("/{report_id}/execute", response_model=ReportResult)
def execute(report_id: int, body: ExecuteRequest, user: CurrentUser = Depends(get_current_user),
            db: Session = Depends(get_db)):
    r, _acc = report_service.get_report_for(db, report_id, user, "can_execute")
    cfg = ReportConfig.model_validate(r.config_json)
    started = datetime.now()
    try:
        res = report_service.run_report(db, cfg, user, page=body.page, page_size=body.page_size, search=body.search,
                                        sort_override=body.sort_override, params=body.parameters)
    except ReportValidationError as e:
        report_service.log_execution(db, user_id=user.id, execution_type="EXECUTE", status="FAILED", report=r,
                                     config=cfg, error=str(e), started_at=started)
        raise
    report_service.log_execution(db, user_id=user.id, execution_type="EXECUTE", status="SUCCESS", report=r, config=cfg,
                                 row_count=res.total_rows, duration_ms=res.execution_ms, started_at=started)
    return res


@router.post("/{report_id}/export", response_model=ExportOut, status_code=202)
def export_report(report_id: int, body: ExportRequest, user: CurrentUser = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    r, _acc = report_service.get_report_for(db, report_id, user, "can_export")
    cfg = ReportConfig.model_validate(r.config_json)
    res = report_service.run_report(db, cfg, user, page=1, page_size=1, params=body.parameters)
    exp = export_service.create_export(db, cfg, user, body.format, body.parameters, title=r.name, report_id=r.id,
                                       total_rows=res.total_rows)
    return export_out(exp)


@router.post("/{report_id}/favorite")
def toggle_favorite(report_id: int, user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    r, _acc = report_service.get_report_for(db, report_id, user)
    fav = db.scalar(select(ReportFavorite).where(ReportFavorite.report_id == r.id, ReportFavorite.user_id == user.id))
    if fav:
        db.delete(fav)
        db.commit()
        return {"is_favorite": False}
    db.add(ReportFavorite(report_id=r.id, user_id=user.id, created_by=user.id))
    db.commit()
    return {"is_favorite": True}


@router.put("/{report_id}/share")
def share(report_id: int, body: ShareRequest, user: CurrentUser = Depends(require(Perm.REPORT_SHARE)),
          db: Session = Depends(get_db)):
    r, _acc = report_service.get_report_for(db, report_id, user, "can_share")
    existing = {p.user_id: p for p in db.scalars(select(ReportUserPermission).where(ReportUserPermission.report_id == r.id))}
    wanted = {s.user_id: s for s in body.shares if s.user_id != r.owner_id}
    for uid in wanted:
        target = db.get(AppUser, uid)
        if target is None or not target.is_active:
            raise HTTPException(status_code=400, detail=f"User {uid} does not exist")
    for uid, p in existing.items():
        if uid not in wanted:
            db.delete(p)
    for uid, s in wanted.items():
        p = existing.get(uid) or ReportUserPermission(report_id=r.id, user_id=uid, created_by=user.id)
        p.can_view, p.can_edit, p.can_execute = True, s.can_edit, s.can_execute
        p.can_export, p.can_schedule, p.is_active, p.modified_by = s.can_export, s.can_schedule, True, user.id
        db.add(p)
    if body.visibility:
        r.visibility = body.visibility
    elif wanted and r.visibility == "PRIVATE":
        r.visibility = "SHARED"
    elif not wanted and r.visibility == "SHARED":
        r.visibility = "PRIVATE"
    db.commit()
    return get_report(report_id, user, db)


@router.post("/{report_id}/schedule", status_code=201)
def create_schedule(report_id: int, body: ScheduleIn, user: CurrentUser = Depends(require(Perm.REPORT_SCHEDULE)),
                    db: Session = Depends(get_db)):
    r, _acc = report_service.get_report_for(db, report_id, user, "can_schedule")
    if not body.recipients:
        raise HTTPException(status_code=422, detail="At least one e-mail recipient is required")
    s = ReportSchedule(report_id=r.id, owner_id=user.id, name=body.name or f"{r.name} ({body.frequency.title()})",
                       frequency=body.frequency, time_of_day=body.time_of_day, day_of_week=body.day_of_week,
                       day_of_month=body.day_of_month, cron_expression=body.cron_expression,
                       export_format=body.export_format, recipients=body.recipients, parameters=body.parameters,
                       is_active=body.is_active, max_retries=body.max_retries, created_by=user.id, modified_by=user.id)
    try:
        s.next_run_at = compute_next_run(s, datetime.now())
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    # parameters must satisfy the report before we accept the schedule
    cfg = ReportConfig.model_validate(r.config_json)
    report_service.ensure_valid(db, cfg, user, body.parameters)
    db.add(s)
    db.commit()
    db.refresh(s)
    return schedule_out(s)
