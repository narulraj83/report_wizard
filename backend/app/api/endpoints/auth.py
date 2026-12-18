from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import ROLE_PERMISSIONS, CurrentUser, create_access_token, get_current_user, verify_password
from app.models.user import AppUser
from app.schemas.api import LoginRequest, TokenResponse, UserOut

router = APIRouter(prefix="/auth", tags=["Authentication"])


def user_out(u: AppUser) -> UserOut:
    return UserOut(id=u.id, username=u.username, full_name=u.full_name, email=u.email, role=u.role,
                   scope_level=u.scope_level, scope_ids=list(u.scope_ids or []),
                   permissions=sorted(ROLE_PERMISSIONS.get(u.role, set())), is_active=u.is_active)


def _authenticate(db: Session, username: str, password: str) -> TokenResponse:
    u = db.scalar(select(AppUser).where(AppUser.username == username))
    if u is None or not u.is_active or not verify_password(password, u.password_hash):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    token = create_access_token(u.username, {"role": u.role})
    return TokenResponse(access_token=token, expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60, user=user_out(u))


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    return _authenticate(db, body.username, body.password)


@router.post("/token", response_model=TokenResponse, include_in_schema=True)
def token(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """OAuth2 password flow (used by the Swagger 'Authorize' button)."""
    return _authenticate(db, form.username, form.password)


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return user_out(db.get(AppUser, user.id))


@router.get("/users")
def list_users_for_sharing(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Minimal user directory for the share dialog."""
    rows = db.scalars(select(AppUser).where(AppUser.is_active.is_(True)).order_by(AppUser.full_name))
    return [{"id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role} for u in rows if u.id != user.id]
