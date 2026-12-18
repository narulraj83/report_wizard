"""Test fixtures: an isolated, migrated and seeded SQLite database per test session."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="clms_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["EXPORT_DIR"] = str(_TMP / "exports")
os.environ["SCHEDULER_ENABLED"] = "false"
os.environ["AI_PROVIDER"] = "rules"
os.environ["OPENAI_API_KEY"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.core.security import build_current_user  # noqa: E402
from app.models import AppUser  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _database():
    from app.utils.init_db import migrate
    from app.utils.seed import seed_all

    migrate()
    with SessionLocal() as db:
        seed_all(db, with_history=False)
    yield


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture(scope="session")
def client(_database):
    from app.main import app

    with TestClient(app) as c:
        yield c


def _token(client, username, password):
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def admin_h(client):
    return _token(client, "admin", "Admin@123")


@pytest.fixture(scope="session")
def designer_h(client):
    return _token(client, "designer", "Designer@123")


@pytest.fixture(scope="session")
def manager_h(client):
    return _token(client, "madurai.manager", "Manager@123")


@pytest.fixture(scope="session")
def viewer_h(client):
    return _token(client, "viewer", "Viewer@123")


def current_user(db, username):
    return build_current_user(db, db.scalar(select(AppUser).where(AppUser.username == username)))


@pytest.fixture()
def admin(db):
    return current_user(db, "admin")


@pytest.fixture()
def manager(db):
    return current_user(db, "madurai.manager")


def cfg(module, columns=(), conditions=(), logic="AND", **kw):
    """Build a ReportConfig dict quickly."""
    return {
        "module": module,
        "columns": [{"field": c} for c in columns],
        "filters": {"type": "group", "logic": logic, "conditions": list(conditions)},
        **kw,
    }


def cond(field, op, value=None, value2=None):
    return {"type": "condition", "field": field, "operator": op, "value": value, "value2": value2}
