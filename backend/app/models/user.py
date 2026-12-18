from __future__ import annotations

from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import AuditMixin, Base


class AppUser(AuditMixin, Base):
    """Application user. Scope restricts the CLMS hierarchy the user can see."""

    __tablename__ = "app_user"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(160))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(30), default="VIEWER", index=True)
    # ALL | GROUP | LEGAL_ENTITY | UNIT | CONTRACTOR
    scope_level: Mapped[str] = mapped_column(String(20), default="ALL")
    scope_ids: Mapped[list | None] = mapped_column(JSON, default=list)
