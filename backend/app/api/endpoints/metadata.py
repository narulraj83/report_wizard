from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import CurrentUser, get_current_user
from app.models.report import ReportCategory
from app.schemas.report_config import AGG_LABELS, OPERATOR_LABELS
from app.services import report_service
from app.services.filter_service import DYNAMIC_TOKENS
from app.services.metadata_service import (
    OPERATORS_BY_TYPE,
    ModuleMeta,
    field_to_dict,
    join_to_dict,
    module_to_dict,
    registry,
)

router = APIRouter(prefix="/metadata", tags=["Metadata"])


def _module(db: Session, module_id: str) -> ModuleMeta:
    m = registry.by_id(db, int(module_id)) if module_id.isdigit() else registry.get(db, module_id)
    if m is None:
        raise HTTPException(status_code=404, detail="Module not found")
    return m


@router.get("/modules")
def modules(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return [module_to_dict(m, user) for m in registry.load(db).values()]


@router.get("/fields/{module_id}")
def fields(module_id: str, user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Fields of a module (by numeric id or module key). Sensitive fields are omitted for unauthorised users."""
    m = _module(db, module_id)
    return {"module": module_to_dict(m, user), "fields": [field_to_dict(f) for f in m.visible_fields(user)]}


@router.get("/joins/{module_id}")
def joins(module_id: str, user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Approved relationships available to a module (entity names only - no physical join conditions)."""
    m = _module(db, module_id)
    return {"module": m.key, "base_entity": m.base_table.replace("_", " ").title(),
            "joins": [join_to_dict(j, m) for j in m.joins.values()]}


@router.get("/fields/{module_id}/{field_key}/values")
def lookup_values(module_id: str, field_key: str, search: str | None = Query(default=None, max_length=60),
                  user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Dynamic lookup values for multi-select filters (scoped to the user's data access)."""
    m = _module(db, module_id)
    return {"values": report_service.distinct_values(db, m, field_key, user, search)}


@router.get("/operators")
def operators(user: CurrentUser = Depends(get_current_user)):
    return {"operators": OPERATOR_LABELS, "by_type": OPERATORS_BY_TYPE, "aggregations": AGG_LABELS,
            "date_tokens": DYNAMIC_TOKENS}


@router.get("/categories")
def categories(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(ReportCategory).where(ReportCategory.is_active.is_(True)).order_by(ReportCategory.display_order))
    return [{"id": c.id, "code": c.code, "name": c.name, "description": c.description} for c in rows]
