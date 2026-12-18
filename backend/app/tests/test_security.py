"""Authentication, authorisation, data scope and SQL-injection prevention."""
from __future__ import annotations

from dataclasses import replace

import pytest
from sqlalchemy import func, select

from app.models import Contractor, Employee, Unit
from app.schemas.report_config import ReportConfig
from app.services.metadata_service import JoinMeta, registry
from app.services.query_builder import QueryBuilder, ReportValidationError
from app.services.report_service import run_report
from app.tests.conftest import cfg, cond


# ------------------------------------------------------------------ authentication
def test_login_and_me(client, admin_h):
    r = client.get("/api/v1/auth/me", headers=admin_h)
    assert r.status_code == 200 and r.json()["role"] == "ADMIN"


def test_bad_password(client):
    assert client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"}).status_code == 401


def test_requires_token(client):
    assert client.get("/api/v1/metadata/modules").status_code == 401
    assert client.get("/api/v1/reports", headers={"Authorization": "Bearer not-a-jwt"}).status_code == 401


def test_tampered_token_rejected(client, admin_h):
    token = admin_h["Authorization"].split()[1]
    head, body, sig = token.split(".")
    bad = f"{head}.{body}.{sig[:-2]}AA"
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bad}"}).status_code == 401


# ------------------------------------------------------------------ authorisation
def test_viewer_cannot_create_or_export(client, viewer_h):
    body = {"name": "x", "config": cfg("employee", ["employee_code"])}
    assert client.post("/api/v1/reports", json=body, headers=viewer_h).status_code == 403
    assert client.post("/api/v1/reports/export", json={"config": body["config"], "format": "csv"},
                       headers=viewer_h).status_code == 403
    assert client.post("/api/v1/ai/generate-report", json={"prompt": "show employees"}, headers=viewer_h).status_code == 403


def test_admin_endpoints_need_admin(client, manager_h, admin_h):
    assert client.get("/api/v1/admin/users", headers=manager_h).status_code == 403
    assert client.get("/api/v1/admin/users", headers=admin_h).status_code == 200


def test_sensitive_fields_hidden_and_rejected(client, manager_h, designer_h):
    fields = {f["key"] for f in client.get("/api/v1/metadata/fields/contractor", headers=manager_h).json()["fields"]}
    assert "pan" not in fields and "mobile_number" not in fields
    fields_d = {f["key"] for f in client.get("/api/v1/metadata/fields/contractor", headers=designer_h).json()["fields"]}
    assert "pan" in fields_d
    r = client.post("/api/v1/reports/preview", json={"config": cfg("contractor", ["contractor_name", "pan"])}, headers=manager_h)
    assert r.status_code == 422 and "restricted" in r.text.lower()
    r = client.post("/api/v1/reports/preview", json={"config": cfg("contractor", ["contractor_name"], [cond("pan", "is_empty")])},
                    headers=manager_h)
    assert r.status_code == 422


def test_metadata_does_not_expose_schema(client, admin_h):
    body = client.get("/api/v1/metadata/fields/employee", headers=admin_h).text
    for leak in ("emp_code", "\"column\"", "table_alias", "contractor_id"):
        assert leak not in body
    joins = client.get("/api/v1/metadata/joins/employee", headers=admin_h).json()
    assert all("child_column" not in j and "parent_column" not in j for j in joins["joins"])


# ------------------------------------------------------------------ data scope
def test_unit_scope_enforced(db, manager):
    madurai = db.scalar(select(Unit.id).where(Unit.name == "Madurai Plant"))
    expected = db.scalar(select(func.count()).select_from(Employee).where(Employee.unit_id == madurai))
    res = run_report(db, ReportConfig.model_validate(cfg("employee", ["employee_code", "unit_name"])), manager, page_size=1000)
    assert res.total_rows == expected
    assert {r["unit_name"] for r in res.rows} == {"Madurai Plant"}


def test_scope_cannot_be_bypassed_with_or_filter(db, manager):
    config = cfg("employee", ["unit_name"], [cond("unit_name", "eq", "Pune Plant"), cond("unit_name", "eq", "Madurai Plant")],
                 logic="OR")
    res = run_report(db, ReportConfig.model_validate(config), manager, page_size=1000)
    assert {r["unit_name"] for r in res.rows} <= {"Madurai Plant"}


def test_lookup_values_are_scoped(client, manager_h):
    vals = client.get("/api/v1/metadata/fields/employee/unit_name/values", headers=manager_h).json()["values"]
    assert vals == ["Madurai Plant"]


# ------------------------------------------------------------------ SQL injection
@pytest.mark.parametrize("payload", [
    "' OR '1'='1", "x'; DROP TABLE employee; --", "\" OR 1=1 --", "Robert'); DELETE FROM contractor;--",
])
def test_injection_in_values_is_literal(db, admin, payload):
    res = run_report(db, ReportConfig.model_validate(cfg("employee", ["employee_code"], [cond("employee_name", "eq", payload)])),
                     admin)
    assert res.total_rows == 0
    res = run_report(db, ReportConfig.model_validate(cfg("employee", ["employee_code"], [cond("employee_name", "contains", payload)])),
                     admin)
    assert res.total_rows == 0
    assert db.scalar(select(func.count()).select_from(Contractor)) > 0  # tables intact


def test_like_wildcards_escaped(db, admin):
    res = run_report(db, ReportConfig.model_validate(cfg("employee", ["employee_code"], [cond("employee_name", "contains", "%")])),
                     admin)
    assert res.total_rows == 0
    res = run_report(db, ReportConfig.model_validate(cfg("employee", ["employee_code"], [cond("employee_name", "contains", "_")])),
                     admin)
    assert res.total_rows == 0


@pytest.mark.parametrize("bad", [
    {"module": "employee", "columns": [{"field": "name; DROP TABLE employee"}]},
    {"module": "employee", "columns": [{"field": "employee_code"}], "sort": [{"field": "1=1 --", "direction": "asc"}]},
    {"module": "employee; --", "columns": [{"field": "employee_code"}]},
    {"module": "employee", "columns": [{"field": "employee_code"}], "group_by": ["employee_code) UNION SELECT"]},
    {"module": "employee", "columns": [{"field": "employee_code"}], "raw_sql": "SELECT * FROM app_user"},
    {"module": "employee", "columns": [{"field": "employee_code"}],
     "filters": {"type": "group", "logic": "AND", "conditions": [{"type": "condition", "field": "employee_code",
                                                                   "operator": "LIKE '%' OR 1=1", "value": "x"}]}},
    {"module": "employee", "columns": [{"field": "employee_code"}], "sort": [{"field": "employee_code", "direction": "asc; DROP"}]},
])
def test_malicious_config_rejected(client, admin_h, bad):
    r = client.post("/api/v1/reports/preview", json={"config": bad}, headers=admin_h)
    assert r.status_code == 422


def test_unknown_field_rejected_by_api(client, admin_h):
    r = client.post("/api/v1/reports/validate", json={"config": cfg("employee", ["password_hash"])}, headers=admin_h)
    assert r.status_code == 200 and r.json()["valid"] is False


def test_unapproved_join_and_table_rejected(db, admin):
    m = registry.get(db, "employee")
    evil = replace(m, joins={**m.joins, "x": JoinMeta("x", "app_user", "e", "id", "id", "LEFT", None)})
    qb = QueryBuilder(evil, admin)
    with pytest.raises(ReportValidationError):
        qb._require("x")
        qb._table_for("x")
    qb2 = QueryBuilder(m, admin)
    with pytest.raises(ReportValidationError):
        qb2._require("not_a_join")


def test_private_report_not_visible_to_others(client, designer_h, manager_h):
    r = client.post("/api/v1/reports", json={"name": "Designer private", "config": cfg("employee", ["employee_code"])},
                    headers=designer_h)
    rid = r.json()["id"]
    assert client.get(f"/api/v1/reports/{rid}", headers=manager_h).status_code == 404
    assert client.post(f"/api/v1/reports/{rid}/execute", json={}, headers=manager_h).status_code == 404
    assert client.put(f"/api/v1/reports/{rid}", json={"name": "hijack"}, headers=manager_h).status_code == 404
