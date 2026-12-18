from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import CurrentUser, Perm, get_current_user, require
from app.models.report import ReportAIHistory
from app.schemas.api import AIAnomalyRequest, AIChatRequest, AIFilterRequest, AIGenerateRequest, AIModifyRequest, AISummaryRequest
from app.schemas.report_config import ReportConfig
from app.services import ai_report_service as ai
from app.services import report_service

router = APIRouter(prefix="/ai", tags=["AI"])


@router.get("/status")
def status(user: CurrentUser = Depends(get_current_user)):
    return {"provider": "llm" if ai.llm_available() else "rules",
            "model": settings.OPENAI_MODEL if ai.llm_available() else "built-in rule engine",
            "enabled": user.has(Perm.AI_USE)}


@router.post("/generate-report")
def generate_report(body: AIGenerateRequest, user: CurrentUser = Depends(require(Perm.AI_USE)), db: Session = Depends(get_db)):
    """Natural language -> validated report configuration (never executed until the user confirms)."""
    return ai.generate_report(db, user, body.prompt, body.module)


@router.post("/modify-report")
def modify_report(body: AIModifyRequest, user: CurrentUser = Depends(require(Perm.AI_USE)), db: Session = Depends(get_db)):
    return ai.modify_report(db, user, body.config, body.instruction)


@router.post("/chat")
def chat(body: AIChatRequest, user: CurrentUser = Depends(require(Perm.AI_USE)), db: Session = Depends(get_db)):
    return ai.chat(db, user, body.message, body.config)


@router.post("/parse-filters")
def parse_filters(body: AIFilterRequest, user: CurrentUser = Depends(require(Perm.AI_USE)), db: Session = Depends(get_db)):
    return ai.parse_filters(db, user, body.module, body.prompt)


@router.post("/summarize-report")
def summarize(body: AISummaryRequest, user: CurrentUser = Depends(require(Perm.AI_USE)), db: Session = Depends(get_db)):
    name = None
    if body.report_id:
        r, _acc = report_service.get_report_for(db, body.report_id, user, "can_execute")
        cfg = ReportConfig.model_validate(r.config_json)
        name = r.name
    elif body.config is not None:
        cfg = body.config
    else:
        raise HTTPException(status_code=422, detail="Provide report_id or config")
    return ai.summarize(db, user, cfg, body.parameters, report_name=name, report_id=body.report_id)


@router.post("/detect-anomalies")
def detect_anomalies(body: AIAnomalyRequest, user: CurrentUser = Depends(require(Perm.AI_USE)), db: Session = Depends(get_db)):
    module = body.module
    if body.report_id and not module:
        r, _acc = report_service.get_report_for(db, body.report_id, user)
        module = r.module.module_key
    return ai.detect_anomalies(db, user, module)


@router.get("/report-suggestions")
def suggestions(module: str | None = Query(None, max_length=40), limit: int = Query(8, ge=1, le=20),
                user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return ai.recommendations(db, user, module, limit)


@router.get("/history")
def history(limit: int = Query(30, ge=1, le=200), user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(ReportAIHistory).where(ReportAIHistory.user_id == user.id)
                      .order_by(ReportAIHistory.created_at.desc(), ReportAIHistory.id.desc()).limit(limit))
    return [{"id": h.id, "action": h.action, "prompt": h.prompt, "provider": h.provider, "status": h.status,
             "created_at": h.created_at, "duration_ms": h.duration_ms} for h in rows]
