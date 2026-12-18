"""Metadata, report CRUD, sharing, execution and history APIs."""
from __future__ import annotations

from app.tests.conftest import cfg, cond


def test_modules_and_fields(client, admin_h):
    mods = client.get("/api/v1/metadata/modules", headers=admin_h).json()
    keys = {m["key"] for m in mods}
    assert {"contractor", "contractor_licence", "employee", "work_order", "attendance", "payroll", "compliance",
            "violation", "organization"} <= keys
    emp = next(m for m in mods if m["key"] == "employee")
    by_id = client.get(f"/api/v1/metadata/fields/{emp['id']}", headers=admin_h).json()
    by_key = client.get("/api/v1/metadata/fields/employee", headers=admin_h).json()
    assert by_id == by_key
    f = {x["key"]: x for x in by_key["fields"]}
    assert "between" in f["date_of_joining"]["operators"] and "contains" in f["employee_name"]["operators"]
    assert f["unit_name"]["groupable"] and f["unit_name"]["lookup"] == "distinct"
    assert client.get("/api/v1/metadata/fields/unknown", headers=admin_h).status_code == 404
    joins = client.get("/api/v1/metadata/joins/employee", headers=admin_h).json()
    assert {j["alias"] for j in joins["joins"]} >= {"c", "u", "d", "dg", "wo"}


def test_lookup_static_and_distinct(client, admin_h):
    st = client.get("/api/v1/metadata/fields/employee/employee_status/values", headers=admin_h).json()["values"]
    assert "Active" in st
    units = client.get("/api/v1/metadata/fields/employee/unit_name/values?search=pl", headers=admin_h).json()["values"]
    assert all("pl" in u.lower() for u in units) and len(units) >= 5


def test_validate_and_preview(client, admin_h):
    body = {"config": cfg("employee", ["employee_code", "employee_name"], [cond("employee_status", "eq", "Active")]),
            "page": 1, "page_size": 10}
    v = client.post("/api/v1/reports/validate", json=body, headers=admin_h).json()
    assert v["valid"] is True
    p = client.post("/api/v1/reports/preview", json=body, headers=admin_h).json()
    assert p["total_rows"] > 10 and len(p["rows"]) == 10 and p["columns"][0]["key"] == "employee_code"


def test_report_lifecycle(client, designer_h, manager_h, admin_h):
    config = cfg("attendance", ["employee_name", "overtime_hours"], [cond("overtime_hours", "gt", 3)],
                 sort=[{"field": "overtime_hours", "direction": "desc"}])
    r = client.post("/api/v1/reports", json={"name": "High OT", "description": "test", "config": config},
                    headers=designer_h)
    assert r.status_code == 201, r.text
    rep = r.json()
    rid = rep["id"]
    assert rep["permissions"]["can_edit"] and rep["visibility"] == "PRIVATE"

    # update creates a new version
    config["columns"].append({"field": "shift_date"})
    u = client.put(f"/api/v1/reports/{rid}", json={"config": config, "name": "High OT v2"}, headers=designer_h).json()
    assert u["version"] == 2 and u["name"] == "High OT v2"

    # execute
    ex = client.post(f"/api/v1/reports/{rid}/execute", json={"page": 1, "page_size": 5}, headers=designer_h).json()
    assert ex["total_rows"] > 0 and all(row["overtime_hours"] > 3 for row in ex["rows"])

    # share with manager (execute only, no export)
    users = client.get("/api/v1/auth/users", headers=designer_h).json()
    mgr_id = next(x["id"] for x in users if x["username"] == "madurai.manager")
    s = client.put(f"/api/v1/reports/{rid}/share", json={"shares": [{"user_id": mgr_id, "can_execute": True}]},
                   headers=designer_h).json()
    assert s["visibility"] == "SHARED" and s["shares"][0]["user_id"] == mgr_id
    shared = client.get("/api/v1/reports?scope=shared", headers=manager_h).json()
    assert any(x["id"] == rid for x in shared["items"])
    mex = client.post(f"/api/v1/reports/{rid}/execute", json={}, headers=manager_h).json()
    assert mex["total_rows"] <= ex["total_rows"]  # manager sees only Madurai data
    assert client.post(f"/api/v1/reports/{rid}/export", json={"format": "csv"}, headers=manager_h).status_code == 403
    assert client.put(f"/api/v1/reports/{rid}", json={"name": "x"}, headers=manager_h).status_code == 403

    # duplicate + favourite
    d = client.post(f"/api/v1/reports/{rid}/duplicate", json={}, headers=manager_h)
    assert d.status_code == 201 and d.json()["owner_id"] == mgr_id and d.json()["name"].startswith("Copy of")
    fav = client.post(f"/api/v1/reports/{rid}/favorite", headers=manager_h).json()
    assert fav["is_favorite"] is True
    favs = client.get("/api/v1/reports?scope=favorites", headers=manager_h).json()
    assert [x["id"] for x in favs["items"]] == [rid]

    # history
    h = client.get(f"/api/v1/reports/execution-history?report_id={rid}", headers=admin_h).json()
    assert h["total"] >= 2 and {i["execution_type"] for i in h["items"]} == {"EXECUTE"}

    # delete (soft)
    assert client.delete(f"/api/v1/reports/{rid}", headers=manager_h).status_code == 403
    assert client.delete(f"/api/v1/reports/{rid}", headers=designer_h).status_code == 204
    assert client.get(f"/api/v1/reports/{rid}", headers=designer_h).status_code == 404


def test_templates_and_dashboard(client, manager_h):
    t = client.get("/api/v1/reports?scope=templates&page_size=50", headers=manager_h).json()
    assert t["total"] == 12
    names = {x["name"] for x in t["items"]}
    assert {"Contractor Licence Expiry", "Unit-wise Manpower Summary", "Overtime Analysis"} <= names
    tid = next(x["id"] for x in t["items"] if x["name"] == "Unit-wise Manpower Summary")
    ex = client.post(f"/api/v1/reports/{tid}/execute", json={}, headers=manager_h).json()
    assert ex["summary_mode"] and ex["total_rows"] == 1
    dash = client.get("/api/v1/reports/dashboard/stats", headers=manager_h).json()
    assert dash["templates"] == 12 and dash["total_reports"] >= 12 and "recent_executions" in dash


def test_draft_can_be_saved_while_invalid(client, designer_h):
    r = client.post("/api/v1/reports", json={"name": "WIP", "is_draft": True, "config": cfg("employee", [])},
                    headers=designer_h)
    assert r.status_code == 201 and r.json()["is_draft"] is True
    r2 = client.post("/api/v1/reports", json={"name": "Not draft", "config": cfg("employee", [])}, headers=designer_h)
    assert r2.status_code == 422


def test_only_admin_creates_templates(client, designer_h):
    r = client.post("/api/v1/reports", json={"name": "T", "is_template": True, "config": cfg("employee", ["employee_code"])},
                    headers=designer_h)
    assert r.status_code == 403
