"""Request/response schemas for the REST API."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.report_config import ReportConfig


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------ auth / users
class LoginRequest(_In):
    username: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    id: int
    username: str
    full_name: str
    email: str | None = None
    role: str
    scope_level: str
    scope_ids: list[int] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)
    is_active: bool = True


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class UserCreate(_In):
    username: str = Field(min_length=3, max_length=60, pattern=r"^[a-zA-Z0-9_.-]+$")
    full_name: str = Field(min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=160)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["ADMIN", "REPORT_DESIGNER", "MANAGER", "VIEWER"] = "VIEWER"
    scope_level: Literal["ALL", "GROUP", "LEGAL_ENTITY", "UNIT", "CONTRACTOR"] = "ALL"
    scope_ids: list[int] = Field(default_factory=list)


class UserUpdate(_In):
    full_name: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=160)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    role: Literal["ADMIN", "REPORT_DESIGNER", "MANAGER", "VIEWER"] | None = None
    scope_level: Literal["ALL", "GROUP", "LEGAL_ENTITY", "UNIT", "CONTRACTOR"] | None = None
    scope_ids: list[int] | None = None
    is_active: bool | None = None


# ------------------------------------------------------------------ reports
Visibility = Literal["PRIVATE", "SHARED", "PUBLIC"]


class ReportCreate(_In):
    name: str = Field(min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=2000)
    category_id: int | None = None
    visibility: Visibility = "PRIVATE"
    is_template: bool = False
    is_draft: bool = False
    config: ReportConfig


class ReportUpdate(_In):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=2000)
    category_id: int | None = None
    visibility: Visibility | None = None
    is_template: bool | None = None
    is_draft: bool | None = None
    config: ReportConfig | None = None


class DuplicateRequest(_In):
    name: str | None = Field(default=None, max_length=150)


class ShareEntry(_In):
    user_id: int
    can_view: bool = True
    can_edit: bool = False
    can_execute: bool = True
    can_export: bool = False
    can_schedule: bool = False


class ShareRequest(_In):
    shares: list[ShareEntry] = Field(default_factory=list, max_length=200)
    visibility: Visibility | None = None


class ExportRequest(_In):
    format: Literal["xlsx", "pdf", "csv"] = "xlsx"
    parameters: dict[str, Any] = Field(default_factory=dict)


class AdhocExportRequest(_In):
    config: ReportConfig
    format: Literal["xlsx", "pdf", "csv"] = "xlsx"
    parameters: dict[str, Any] = Field(default_factory=dict)
    title: str = Field(default="Ad-hoc Report", max_length=150)


class ExportOut(BaseModel):
    id: str
    status: str
    export_format: str
    file_name: str | None = None
    row_count: int | None = None
    error_message: str | None = None
    created_at: datetime | None = None
    completed_at: datetime | None = None
    download_url: str | None = None


# ------------------------------------------------------------------ schedules
class ScheduleIn(_In):
    name: str | None = Field(default=None, max_length=150)
    frequency: Literal["DAILY", "WEEKLY", "MONTHLY", "CUSTOM"] = "DAILY"
    time_of_day: str = Field(default="08:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    day_of_week: int | None = Field(default=None, ge=0, le=6)
    day_of_month: int | None = Field(default=None, ge=1, le=31)
    cron_expression: str | None = Field(default=None, max_length=100)
    export_format: Literal["xlsx", "pdf", "csv"] = "xlsx"
    recipients: list[str] = Field(default_factory=list, max_length=50)
    parameters: dict[str, Any] = Field(default_factory=dict)
    is_active: bool = True
    max_retries: int = Field(default=2, ge=0, le=5)

    @field_validator("recipients")
    @classmethod
    def _emails(cls, v):
        import re

        bad = [e for e in v if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", e)]
        if bad:
            raise ValueError(f"Invalid e-mail address: {', '.join(bad)}")
        return v


class ScheduleUpdate(_In):
    name: str | None = Field(default=None, max_length=150)
    frequency: Literal["DAILY", "WEEKLY", "MONTHLY", "CUSTOM"] | None = None
    time_of_day: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    day_of_week: int | None = Field(default=None, ge=0, le=6)
    day_of_month: int | None = Field(default=None, ge=1, le=31)
    cron_expression: str | None = Field(default=None, max_length=100)
    export_format: Literal["xlsx", "pdf", "csv"] | None = None
    recipients: list[str] | None = None
    parameters: dict[str, Any] | None = None
    is_active: bool | None = None
    max_retries: int | None = Field(default=None, ge=0, le=5)


# ------------------------------------------------------------------ AI
class AIGenerateRequest(_In):
    prompt: str = Field(min_length=3, max_length=1000)
    module: str | None = None


class AIModifyRequest(_In):
    config: dict[str, Any]
    instruction: str = Field(min_length=2, max_length=1000)


class AIChatRequest(_In):
    message: str = Field(min_length=1, max_length=1000)
    config: dict[str, Any] | None = None


class AISummaryRequest(_In):
    config: ReportConfig | None = None
    report_id: int | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)


class AIAnomalyRequest(_In):
    module: str | None = None
    report_id: int | None = None


class AIFilterRequest(_In):
    module: str
    prompt: str = Field(min_length=2, max_length=1000)


class FieldUpdate(_In):
    display_name: str | None = Field(default=None, max_length=120)
    is_active: bool | None = None
    is_sensitive: bool | None = None
    is_filterable: bool | None = None
    is_groupable: bool | None = None
    is_sortable: bool | None = None
    is_aggregatable: bool | None = None
    synonyms: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=1000)

