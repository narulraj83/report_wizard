"""FastAPI application entry point."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.core.config import PROJECT_DIR, settings
from app.services.filter_service import FilterValueError
from app.services.query_builder import ReportValidationError
from app.services.scheduler_service import start_scheduler, stop_scheduler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    description="Metadata-driven, AI-assisted dynamic report wizard for Contract Labour Management.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True, allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(ReportValidationError)
async def _report_validation(_req: Request, exc: ReportValidationError):
    return JSONResponse(status_code=422, content={"detail": "Report configuration is not valid",
                                                  "errors": [e.model_dump() for e in exc.errors]})


@app.exception_handler(FilterValueError)
async def _filter_value(_req: Request, exc: FilterValueError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.get("/api/health", tags=["System"])
def health():
    return {"status": "ok", "app": settings.APP_NAME, "ai_provider": "llm" if settings.ai_enabled else "rules"}


app.include_router(api_router)

# Serve the built React app (frontend/dist) when present - single-process deployment option.
_dist = PROJECT_DIR / "frontend" / "dist"
if _dist.exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        candidate = (_dist / full_path).resolve()
        if full_path and _dist.resolve() in candidate.parents and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(Path(_dist / "index.html"))
