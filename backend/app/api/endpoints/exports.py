from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import CurrentUser, get_current_user
from app.models.report import ReportExport
from app.api.endpoints.reports import export_out

router = APIRouter(prefix="/exports", tags=["Export"])

MEDIA = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "pdf": "application/pdf",
         "csv": "text/csv; charset=utf-8"}


def _get(db: Session, export_id: str, user: CurrentUser) -> ReportExport:
    e = db.get(ReportExport, export_id)
    if e is None or (e.user_id != user.id and not user.is_admin):
        raise HTTPException(status_code=404, detail="Export not found")
    return e


@router.get("")
def my_exports(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(ReportExport).where(ReportExport.user_id == user.id)
                      .order_by(ReportExport.created_at.desc()).limit(50))
    return [export_out(e) for e in rows]


@router.get("/{export_id}")
def export_status(export_id: str, user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return export_out(_get(db, export_id, user))


@router.get("/{export_id}/download")
def download(export_id: str, user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    e = _get(db, export_id, user)
    if e.status != "COMPLETED" or not e.file_path:
        raise HTTPException(status_code=409, detail=f"Export is {e.status.lower()}")
    path = Path(e.file_path).resolve()
    # never serve anything outside the export directory
    if settings.export_dir.resolve() not in path.parents or not path.exists():
        raise HTTPException(status_code=410, detail="Export file is no longer available")
    return FileResponse(path, media_type=MEDIA.get(e.export_format, "application/octet-stream"), filename=e.file_name)
