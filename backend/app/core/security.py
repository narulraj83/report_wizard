"""Authentication (JWT), password hashing, roles/permissions and data scope."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db

# --------------------------------------------------------------------------
# Password hashing (PBKDF2-SHA256, std-lib only)
# --------------------------------------------------------------------------
_ITERATIONS = 240_000


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _ITERATIONS)
    return f"pbkdf2_sha256${_ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, hashed: str) -> bool:
    try:
        algo, iters, salt_b64, dk_b64 = hashed.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt_b64), int(iters))
        return hmac.compare_digest(dk, base64.b64decode(dk_b64))
    except Exception:
        return False


# --------------------------------------------------------------------------
# Roles and permissions
# --------------------------------------------------------------------------
class Perm:
    REPORT_CREATE = "report.create"
    REPORT_EXECUTE = "report.execute"
    REPORT_EXPORT = "report.export"
    REPORT_SCHEDULE = "report.schedule"
    REPORT_SHARE = "report.share"
    REPORT_DELETE_ANY = "report.delete_any"
    SENSITIVE_VIEW = "field.sensitive"
    AI_USE = "ai.use"
    ADMIN = "admin"


ROLE_PERMISSIONS: dict[str, set[str]] = {
    "ADMIN": {
        Perm.REPORT_CREATE, Perm.REPORT_EXECUTE, Perm.REPORT_EXPORT, Perm.REPORT_SCHEDULE,
        Perm.REPORT_SHARE, Perm.REPORT_DELETE_ANY, Perm.SENSITIVE_VIEW, Perm.AI_USE, Perm.ADMIN,
    },
    "REPORT_DESIGNER": {
        Perm.REPORT_CREATE, Perm.REPORT_EXECUTE, Perm.REPORT_EXPORT, Perm.REPORT_SCHEDULE,
        Perm.REPORT_SHARE, Perm.SENSITIVE_VIEW, Perm.AI_USE,
    },
    "MANAGER": {
        Perm.REPORT_CREATE, Perm.REPORT_EXECUTE, Perm.REPORT_EXPORT, Perm.REPORT_SCHEDULE,
        Perm.REPORT_SHARE, Perm.AI_USE,
    },
    "VIEWER": {Perm.REPORT_EXECUTE},
}

SCOPE_LEVELS = ("ALL", "GROUP", "LEGAL_ENTITY", "UNIT", "CONTRACTOR")


@dataclass
class CurrentUser:
    id: int
    username: str
    full_name: str
    role: str
    permissions: set[str]
    scope_level: str = "ALL"
    # None means unrestricted. Otherwise the set of ids the user may see.
    unit_ids: set[int] | None = None
    contractor_ids: set[int] | None = None
    extra: dict = field(default_factory=dict)

    def has(self, perm: str) -> bool:
        return perm in self.permissions

    @property
    def is_admin(self) -> bool:
        return Perm.ADMIN in self.permissions


# --------------------------------------------------------------------------
# JWT
# --------------------------------------------------------------------------
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


def create_access_token(subject: str, extra: dict | None = None, expires_minutes: int | None = None) -> str:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=expires_minutes or settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {"sub": subject, "iat": now, "exp": exp, "type": "access"}
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])


def resolve_scope(db: Session, user) -> tuple[set[int] | None, set[int] | None]:
    """Translate a user's hierarchy scope into allowed unit / contractor ids."""
    from app.models.clms import Contractor, LegalEntity, Unit

    level = (user.scope_level or "ALL").upper()
    ids = set(user.scope_ids or [])
    if level == "ALL":
        return None, None
    if level == "GROUP":
        units = db.scalars(
            select(Unit.id).join(LegalEntity, Unit.legal_entity_id == LegalEntity.id).where(LegalEntity.group_id.in_(ids))
        ).all()
        return set(units), None
    if level == "LEGAL_ENTITY":
        return set(db.scalars(select(Unit.id).where(Unit.legal_entity_id.in_(ids))).all()), None
    if level == "UNIT":
        return ids, None
    if level == "CONTRACTOR":
        units = set(db.scalars(select(Contractor.unit_id).where(Contractor.id.in_(ids))).all())
        return units, ids
    return set(), set()  # unknown scope -> nothing


def build_current_user(db: Session, user) -> CurrentUser:
    unit_ids, contractor_ids = resolve_scope(db, user)
    return CurrentUser(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        role=user.role,
        permissions=set(ROLE_PERMISSIONS.get(user.role, set())),
        scope_level=user.scope_level,
        unit_ids=unit_ids,
        contractor_ids=contractor_ids,
    )


def get_current_user(token: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> CurrentUser:
    from app.models.user import AppUser

    cred_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise cred_exc
    try:
        payload = decode_token(token)
    except jwt.PyJWTError:
        raise cred_exc
    user = db.scalar(select(AppUser).where(AppUser.username == payload.get("sub")))
    if user is None or not user.is_active:
        raise cred_exc
    return build_current_user(db, user)


def require(perm: str):
    """Dependency factory enforcing a permission."""

    def _dep(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not user.has(perm):
            raise HTTPException(status_code=403, detail=f"Permission denied: {perm}")
        return user

    return _dep
