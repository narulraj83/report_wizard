from fastapi import APIRouter

from app.api.endpoints import admin, ai, auth, exports, metadata, reports, schedules

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(metadata.router)
api_router.include_router(schedules.router)  # must precede /reports/{report_id}
api_router.include_router(reports.router)
api_router.include_router(exports.router)
api_router.include_router(ai.router)
api_router.include_router(admin.router)
