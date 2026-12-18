"""AI features (rule engine provider): generation, validation, assistant, summary, anomalies, suggestions."""
from __future__ import annotations

import pytest

from app.tests.conftest import cfg, cond

EXAMPLES = [
    ("Show all active employees contractor-wise.", "employee", "GROUPED", ["contractor_name"],
     {("employee_status", "eq")}),
    ("Show contractors whose licences expire within 30 days.", "contractor_licence", "TABULAR", [],
     {("licence_expiry_date", "between"), ("is_current", "eq")}),
    ("Show unit-wise employee strength.", "employee", "SUMMARY", ["unit_name"], {("employee_status", "eq")}),
    ("Show monthly attendance summary for December 2026.", "attendance", "SUMMARY", ["attendance_month"],
     {("shift_date", "between")}),
    ("Show employees with overtime greater than 20 hours.", "attendance", "SUMMARY", ["employee_code", "employee_name"], set()),
    ("Show pending statutory compliance by contractor.", "compliance", "GROUPED", ["contractor_name"],
     {("compliance_status", "in")}),
    ("Show contractors having more than five open violations.", "violation", "SUMMARY", ["contractor_name"],
     {("closure_status", "in")}),
    ("Show work orders expiring within the next 60 days.", "work_order", "TABULAR", [], {("end_date", "between")}),
]


@pytest.mark.parametrize("prompt,module,rtype,groups,conds", EXAMPLES)
def test_generate_examples(client, admin_h, prompt, module, rtype, groups, conds):
    r = client.post("/api/v1/ai/generate-report", json={"prompt": prompt}, headers=admin_h)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["validation"]["valid"], out["validation"]
    assert out["requires_confirmation"] is True and out["provider"] == "rules"
    c = out["config"]
    assert c["module"] == module and c["report_type"] == rtype and c["group_by"] == groups
    assert conds <= {(x["field"], x["operator"]) for x in c["filters"]["conditions"]}
    # the generated config runs through the normal engine
    p = client.post("/api/v1/reports/preview", json={"config": c, "page_size": 5}, headers=admin_h)
    assert p.status_code == 200 and p.json()["total_rows"] > 0


def test_generate_having_conditions(client, admin_h):
    c = client.post("/api/v1/ai/generate-report", json={"prompt": EXAMPLES[6][0]}, headers=admin_h).json()["config"]
    assert c["having"] == [{"aggregate": "count__all", "operator": "gt", "value": 5.0, "value2": None}]
    c = client.post("/api/v1/ai/generate-report", json={"prompt": EXAMPLES[4][0]}, headers=admin_h).json()["config"]
    assert c["having"][0]["aggregate"] == "sum__overtime_hours" and c["having"][0]["value"] == 20


def test_nl_filter_builder(client, admin_h):
    r = client.post("/api/v1/ai/parse-filters", json={"module": "employee",
                                                      "prompt": "Show employees from Trichy unit who joined after January 2026."},
                    headers=admin_h).json()
    assert r["validation"]["valid"]
    got = {(c["field"], c["operator"], c["value"]) for c in r["filters"]["conditions"]}
    assert ("unit_name", "eq", "Trichy Plant") in got and ("date_of_joining", "gt", "2026-01-31") in got


def test_ai_never_returns_sensitive_fields_for_manager(client, manager_h):
    out = client.post("/api/v1/ai/generate-report", json={"prompt": "list contractors with pan and mobile number"},
                      headers=manager_h).json()
    fields = {c["field"] for c in out["config"]["columns"]}
    assert "pan" not in fields and "mobile_number" not in fields
    assert out["validation"]["valid"]


def test_modify_report(client, admin_h):
    base = cfg("employee", ["employee_code", "employee_name", "contractor_name"])
    r = client.post("/api/v1/ai/modify-report", json={"config": base, "instruction": "Group this report by contractor"},
                    headers=admin_h).json()
    assert r["config"]["group_by"] == ["contractor_name"] and r["config"]["report_type"] == "GROUPED" and r["changes"]
    r2 = client.post("/api/v1/ai/modify-report", json={"config": r["config"], "instruction": "Add a filter for active employees"},
                     headers=admin_h).json()
    assert {"field": "employee_status", "operator": "eq", "value": "Active"}.items() <= r2["config"]["filters"]["conditions"][0].items()
    r3 = client.post("/api/v1/ai/modify-report", json={"config": r2["config"], "instruction": "sort by date of joining descending"},
                     headers=admin_h).json()
    assert r3["config"]["sort"] == [{"field": "date_of_joining", "direction": "desc"}]
    r4 = client.post("/api/v1/ai/modify-report", json={"config": r3["config"], "instruction": "remove all filters"},
                     headers=admin_h).json()
    assert r4["config"]["filters"]["conditions"] == []


def test_chat_question_and_generation(client, admin_h):
    q = client.post("/api/v1/ai/chat", json={"message": "Which fields should I select for a contractor performance report?"},
                    headers=admin_h).json()
    assert q["action"] == "answer" and "Contractor" in q["reply"] and q["config"]["module"] == "violation"
    h = client.post("/api/v1/ai/chat", json={"message": "How can I identify expired contractor licences?"}, headers=admin_h).json()
    assert h["action"] == "generate" and h["config"]["module"] in ("contractor_licence", "contractor")
    g = client.post("/api/v1/ai/chat", json={"message": "Create a unit-wise attendance report"}, headers=admin_h).json()
    assert g["config"]["module"] == "attendance" and "unit_name" in g["config"]["group_by"]


def test_chat_explain_uses_real_results(client, admin_h):
    c = cfg("violation", [], [], report_type="SUMMARY", group_by=["contractor_name"],
            aggregations=[{"field": "*", "function": "COUNT"}])
    r = client.post("/api/v1/ai/chat", json={"message": "Explain this report result", "config": c}, headers=admin_h).json()
    assert r["action"] == "answer" and "groups" in r["reply"]


def test_summary_is_derived_from_data(client, admin_h):
    config = cfg("employee", ["employee_code", "unit_name", "employee_status"], [cond("employee_status", "eq", "Active")])
    prev = client.post("/api/v1/reports/preview", json={"config": config, "page_size": 1}, headers=admin_h).json()
    s = client.post("/api/v1/ai/summarize-report", json={"config": config}, headers=admin_h).json()
    assert f"{prev['total_rows']:,} records" in s["summary"]
    assert s["facts"]["total_rows"] == prev["total_rows"]
    units = next(d for d in s["facts"]["dimensions"] if d["key"] == "unit_name")
    assert units["distinct"] == 6


def test_summary_empty_result(client, admin_h):
    config = cfg("employee", ["employee_code"], [cond("employee_name", "eq", "Nobody At All")])
    s = client.post("/api/v1/ai/summarize-report", json={"config": config}, headers=admin_h).json()
    assert "no records" in s["summary"].lower()


def test_anomalies(client, admin_h, manager_h):
    a = client.post("/api/v1/ai/detect-anomalies", json={}, headers=admin_h).json()
    codes = {x["code"] for x in a["anomalies"]}
    assert {"DUPLICATE_EMPLOYEE_CODE", "EXPIRED_LICENCE", "UNUSUAL_OVERTIME", "WAGE_DISCREPANCY", "MISSING_SUBMISSION",
            "REPEATED_VIOLATION", "ATTENDANCE_GAP", "MISSING_CONTRACTOR_DETAILS"} <= codes
    assert "not confirmed" in a["disclaimer"].lower()
    for x in a["anomalies"]:
        assert x["count"] >= len(x["records"]) > 0 and x["reason"]
    m = client.post("/api/v1/ai/detect-anomalies", json={"module": "payroll"}, headers=manager_h).json()
    assert {x["code"] for x in m["anomalies"]} <= {"WAGE_DISCREPANCY"} and m["checks_run"] == 1


def test_suggestions(client, admin_h):
    s = client.get("/api/v1/ai/report-suggestions", headers=admin_h).json()
    assert s["suggestions"] and {x["type"] for x in s["suggestions"]} & {"template", "prompt", "popular", "recent"}
    s2 = client.get("/api/v1/ai/report-suggestions?module=payroll", headers=admin_h).json()
    assert all(x["module"] == "payroll" for x in s2["suggestions"])


def test_ai_history_recorded(client, admin_h):
    h = client.get("/api/v1/ai/history", headers=admin_h).json()
    assert {x["action"] for x in h} >= {"GENERATE"}
