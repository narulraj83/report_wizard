"""Administration: users, hierarchy lookup and metadata registry maintenance."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import CurrentUser, Perm, hash_password, require
from app.models.clms import Contractor, LegalEntity, OrgGroup, Unit
from app.models.report import ReportAIHistory, ReportExecutionLog, ReportFieldMaster, ReportModuleMaster
from app.models.user import AppUser
from app.schemas.api import FieldUpdate, UserCreate, UserUpdate
from app.api.endpoints.auth import user_out
from app.services.metadata_service import registry

router = APIRouter(prefix="/admin", tags=["Administration"])
admin_only = require(Perm.ADMIN)


@router.get("/users")
def users(user: CurrentUser = Depends(admin_only), db: Session = Depends(get_db)):
    return [user_out(u) for u in db.scalars(select(AppUser).order_by(AppUser.id))]


@router.post("/users", status_code=201)
def create_user(body: UserCreate, user: CurrentUser = Depends(admin_only), db: Session = Depends(get_db)):
    if db.scalar(select(AppUser).where(AppUser.username == body.username)):
        raise HTTPException(status_code=409, detail="Username already exists")
    u = AppUser(username=body.username, full_name=body.full_name, email=body.email,
                password_hash=hash_password(body.password), role=body.role, scope_level=body.scope_level,
                scope_ids=body.scope_ids, created_by=user.id)
    db.add(u)
    db.commit()
    return user_out(u)


@router.put("/users/{user_id}")
def update_user(user_id: int, body: UserUpdate, user: CurrentUser = Depends(admin_only), db: Session = Depends(get_db)):
    u = db.get(AppUser, user_id)
    if u is None:
        raise HTTPException(status_code=404, detail="User not found")
    data = body.model_dump(exclude_unset=True)
    if "password" in data:
        u.password_hash = hash_password(data.pop("password"))
    if u.id == user.id and (data.get("is_active") is False or data.get("role", "ADMIN") != "ADMIN"):
        raise HTTPException(status_code=400, detail="You cannot deactivate or demote yourself")
    for k, v in data.items():
        setattr(u, k, v)
    u.modified_by = user.id
    db.commit()
    return user_out(u)


@router.get("/hierarchy")
def hierarchy(user: CurrentUser = Depends(admin_only), db: Session = Depends(get_db)):
    return {
        "groups": [{"id": g.id, "name": g.name} for g in db.scalars(select(OrgGroup))],
        "legal_entities": [{"id": e.id, "name": e.name, "group_id": e.group_id} for e in db.scalars(select(LegalEntity))],
        "units": [{"id": u.id, "name": u.name, "legal_entity_id": u.legal_entity_id} for u in db.scalars(select(Unit))],
        "contractors": [{"id": c.id, "name": c.name, "unit_id": c.unit_id} for c in db.scalars(select(Contractor))],
    }


@router.get("/metadata/modules")
def admin_modules(user: CurrentUser = Depends(admin_only), db: Session = Depends(get_db)):
    out = []
    for m in db.scalars(select(ReportModuleMaster).order_by(ReportModuleMaster.display_order)):
        out.append({"id": m.id, "key": m.module_key, "name": m.name, "is_active": m.is_active,
                    "fields": [{"id": f.id, "key": f.field_key, "display_name": f.display_name, "data_type": f.data_type,
                                "category": f.field_category, "is_active": f.is_active, "is_sensitive": f.is_sensitive,
                                "is_filterable": f.is_filterable, "is_groupable": f.is_groupable,
                                "is_sortable": f.is_sortable, "is_aggregatable": f.is_aggregatable,
                                "synonyms": f.synonyms, "computed": bool(f.expression_key)} for f in m.fields]})
    return out


@router.put("/metadata/fields/{field_id}")
def update_field(field_id: int, body: FieldUpdate, user: CurrentUser = Depends(admin_only), db: Session = Depends(get_db)):
    f = db.get(ReportFieldMaster, field_id)
    if f is None:
        raise HTTPException(status_code=404, detail="Field not found")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(f, k, v)
    f.modified_by = user.id
    db.commit()
    registry.invalidate()
    return {"id": f.id, "key": f.field_key, "updated": True}


@router.get("/stats")
def stats(user: CurrentUser = Depends(admin_only), db: Session = Depends(get_db)):
    return {
        "executions": db.scalar(select(func.count()).select_from(ReportExecutionLog)),
        "failed_executions": db.scalar(select(func.count()).select_from(ReportExecutionLog).where(
            ReportExecutionLog.status == "FAILED")),
        "ai_requests": db.scalar(select(func.count()).select_from(ReportAIHistory)),
        "users": db.scalar(select(func.count()).select_from(AppUser)),
    }
