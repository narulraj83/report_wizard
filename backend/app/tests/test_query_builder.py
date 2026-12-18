"""Dynamic query engine: operators, nested logic, joins, grouping, aggregation, sorting, pagination."""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import func, select

from app.models import Attendance, Contractor, ContractorLicence, Employee, Payroll, Unit
from app.schemas.report_config import ReportConfig, SortConfig
from app.services.query_builder import ReportValidationError
from app.services.report_service import run_report
from app.tests.conftest import cfg, cond


def run(db, user, config, **kw):
    if kw.get("sort_override"):
        kw["sort_override"] = [SortConfig.model_validate(s) for s in kw["sort_override"]]
    return run_report(db, ReportConfig.model_validate(config), user, **kw)


# ------------------------------------------------------------------ operators
def test_eq_is_case_insensitive(db, admin):
    expected = db.scalar(select(func.count()).select_from(Employee).where(Employee.status == "Active"))
    res = run(db, admin, cfg("employee", ["employee_code"], [cond("employee_status", "eq", "active")]))
    assert res.total_rows == expected > 0


def test_neq_includes_nulls(db, admin):
    total = db.scalar(select(func.count()).select_from(Employee))
    active = db.scalar(select(func.count()).select_from(Employee).where(Employee.status == "Active"))
    res = run(db, admin, cfg("employee", ["employee_code"], [cond("employee_status", "neq", "Active")]))
    assert res.total_rows == total - active


@pytest.mark.parametrize("op,value,check", [
    ("contains", "murugan", lambda n: "murugan" in n.lower()),
    ("not_contains", "murugan", lambda n: "murugan" not in n.lower()),
    ("starts_with", "Sri", lambda n: n.lower().startswith("sri")),
    ("ends_with", "Services", lambda n: n.lower().endswith("services")),
])
def test_text_operators(db, admin, op, value, check):
    res = run(db, admin, cfg("contractor", ["contractor_name"], [cond("contractor_name", op, value)]), page_size=100)
    assert res.total_rows > 0
    assert all(check(r["contractor_name"]) for r in res.rows)


@pytest.mark.parametrize("op,value,check", [
    ("gt", 3, lambda v: v > 3), ("lt", 2, lambda v: v < 2), ("gte", 4, lambda v: v >= 4), ("lte", 1, lambda v: v <= 1),
])
def test_numeric_operators(db, admin, op, value, check):
    res = run(db, admin, cfg("attendance", ["overtime_hours"], [cond("overtime_hours", op, value)]), page_size=200)
    assert res.total_rows > 0
    assert all(check(r["overtime_hours"]) for r in res.rows)


def test_between_numeric_and_dates(db, admin):
    res = run(db, admin, cfg("attendance", ["overtime_hours"], [cond("overtime_hours", "between", 2, 3)]), page_size=500)
    assert res.total_rows > 0 and all(2 <= r["overtime_hours"] <= 3 for r in res.rows)
    lo, hi = date.today() - timedelta(days=5), date.today() - timedelta(days=1)
    res = run(db, admin, cfg("attendance", ["shift_date"], [cond("shift_date", "between", lo.isoformat(), hi.isoformat())]),
              page_size=1000)
    assert res.total_rows > 0
    assert all(lo.isoformat() <= r["shift_date"] <= hi.isoformat() for r in res.rows)


def test_in_and_not_in(db, admin):
    res = run(db, admin, cfg("employee", ["employee_status"], [cond("employee_status", "in", ["Resigned", "Terminated"])]),
              page_size=500)
    assert res.total_rows > 0 and {r["employee_status"] for r in res.rows} <= {"Resigned", "Terminated"}
    res2 = run(db, admin, cfg("employee", ["employee_status"], [cond("employee_status", "not_in", ["Active"])]), page_size=500)
    assert "Active" not in {r["employee_status"] for r in res2.rows}


def test_is_empty_and_not_empty(db, admin):
    empty = run(db, admin, cfg("contractor", ["contractor_name", "gstin"], [cond("gstin", "is_empty")]))
    filled = run(db, admin, cfg("contractor", ["contractor_name", "gstin"], [cond("gstin", "is_not_empty")]))
    total = db.scalar(select(func.count()).select_from(Contractor))
    assert empty.total_rows > 0 and empty.total_rows + filled.total_rows == total


def test_dynamic_date_tokens(db, admin):
    res = run(db, admin, cfg("contractor_licence", ["licence_expiry_date", "days_remaining"],
                             [cond("is_current", "eq", True), cond("licence_expiry_date", "between", "@today", "@today+30")]))
    expected = db.scalar(select(func.count()).select_from(ContractorLicence).where(
        ContractorLicence.is_current.is_(True),
        ContractorLicence.expiry_date.between(date.today(), date.today() + timedelta(days=30))))
    assert res.total_rows == expected > 0
    assert all(0 <= r["days_remaining"] <= 30 for r in res.rows)


def test_report_parameters(db, admin):
    config = cfg("employee", ["employee_code"], [cond("employee_status", "eq", "@param:status")])
    with pytest.raises(ReportValidationError):
        run(db, admin, config)
    res = run(db, admin, config, params={"status": "Resigned"})
    assert res.total_rows > 0


# ------------------------------------------------------------------ nested AND / OR
def test_nested_and_or(db, admin):
    config = cfg("employee", ["employee_code", "gender", "unit_name", "employee_status"], [
        cond("employee_status", "eq", "Active"),
        {"type": "group", "logic": "OR", "conditions": [cond("gender", "eq", "Female"), cond("unit_name", "eq", "Pune Plant")]},
    ])
    res = run(db, admin, config, page_size=1000)
    assert res.total_rows > 0
    for r in res.rows:
        assert r["employee_status"] == "Active" and (r["gender"] == "Female" or r["unit_name"] == "Pune Plant")
    pune = db.scalar(select(Unit.id).where(Unit.name == "Pune Plant"))
    expected = db.scalar(select(func.count()).select_from(Employee).where(
        Employee.status == "Active", (Employee.gender == "Female") | (Employee.unit_id == pune)))
    assert res.total_rows == expected
    assert "OR" in res.applied_filters[0]


def test_top_level_or(db, admin):
    res = run(db, admin, cfg("violation", ["severity"], [cond("severity", "eq", "Critical"), cond("severity", "eq", "Low")],
                             logic="OR"), page_size=200)
    assert res.total_rows > 0 and {r["severity"] for r in res.rows} <= {"Critical", "Low"}


# ------------------------------------------------------------------ joins
def test_multi_table_join(db, admin):
    res = run(db, admin, cfg("attendance", ["employee_name", "contractor_name", "unit_name", "department_name", "shift_date"]),
              page_size=5)
    assert res.total_rows == db.scalar(select(func.count()).select_from(Attendance))
    assert all(r["contractor_name"] and r["unit_name"] for r in res.rows)


def test_join_extra_condition_current_licence(db, admin):
    res = run(db, admin, cfg("contractor", ["contractor_name", "licence_number"]), page_size=100)
    # one row per contractor even though each has several licences (only the current one is joined)
    assert res.total_rows == db.scalar(select(func.count()).select_from(Contractor))


# ------------------------------------------------------------------ grouping / aggregation
def test_grouped_detail_with_subtotals(db, admin):
    config = cfg("employee", ["employee_code", "employee_name"], [cond("employee_status", "eq", "Active")],
                 report_type="GROUPED", group_by=["unit_name", "contractor_name"],
                 aggregations=[{"field": "*", "function": "COUNT"}])
    res = run(db, admin, config, page_size=1000)
    kinds = [d.kind for d in res.display_rows]
    assert kinds[0] == "header" and "subtotal" in kinds
    subs_lvl1 = [d for d in res.display_rows if d.kind == "subtotal" and d.level == 1]
    assert sum(d.values["count__all"] for d in subs_lvl1) == res.total_rows == res.grand_total["count__all"]


def test_grouped_pagination_continuation(db, admin):
    config = cfg("employee", ["employee_code"], [], report_type="GROUPED", group_by=["unit_name"],
                 aggregations=[{"field": "*", "function": "COUNT"}])
    p2 = run(db, admin, config, page=2, page_size=40)
    first_header = p2.display_rows[0]
    assert first_header.kind == "header"
    assert len([d for d in p2.display_rows if d.kind == "data"]) == 40


def test_summary_aggregations_match_sql(db, admin):
    month = db.scalar(select(func.max(Payroll.payroll_month)))
    config = cfg("payroll", [], [cond("payroll_month", "eq", month)], report_type="SUMMARY", group_by=["contractor_name"],
                 aggregations=[{"field": "net_salary", "function": "SUM"}, {"field": "employee_code", "function": "COUNT_DISTINCT"},
                               {"field": "gross_salary", "function": "AVG"}, {"field": "net_salary", "function": "MAX"},
                               {"field": "net_salary", "function": "MIN"}],
                 sort=[{"field": "sum__net_salary", "direction": "desc"}])
    res = run(db, admin, config, page_size=100)
    total_net = float(db.scalar(select(func.sum(Payroll.net)).where(Payroll.payroll_month == month)))
    assert abs(sum(r["sum__net_salary"] for r in res.rows) - total_net) < 1
    assert abs(res.grand_total["sum__net_salary"] - total_net) < 1
    nets = [r["sum__net_salary"] for r in res.rows]
    assert nets == sorted(nets, reverse=True)
    assert all(r["min__net_salary"] <= r["max__net_salary"] for r in res.rows)
    assert [c.key for c in res.columns][:2] == ["contractor_name", "sum__net_salary"]


def test_having_condition(db, admin):
    config = cfg("violation", [], [], report_type="SUMMARY", group_by=["contractor_name"],
                 aggregations=[{"field": "*", "function": "COUNT"}],
                 having=[{"aggregate": "count__all", "operator": "gt", "value": 5}])
    res = run(db, admin, config)
    assert res.total_rows >= 1 and all(r["count__all"] > 5 for r in res.rows)


def test_multi_level_summary_subtotals(db, admin):
    config = cfg("attendance", [], [cond("shift_date", "gte", "@today-3")], report_type="SUMMARY",
                 group_by=["shift_date", "attendance_status"], aggregations=[{"field": "*", "function": "COUNT"}])
    res = run(db, admin, config, page_size=100)
    subs = [d for d in res.display_rows if d.kind == "subtotal"]
    assert subs and all(d.level == 1 for d in subs)
    assert sum(d.values["count__all"] for d in subs) == res.grand_total["count__all"]


# ------------------------------------------------------------------ sorting / pagination / search
def test_multi_sort(db, admin):
    config = cfg("employee", ["unit_name", "employee_name"],
                 sort=[{"field": "unit_name", "direction": "desc"}, {"field": "employee_name", "direction": "asc"}])
    rows = run(db, admin, config, page_size=1000).rows
    keys = [(r["unit_name"], r["employee_name"]) for r in rows]
    assert keys == sorted(keys, key=lambda k: (tuple(-ord(c) for c in k[0]), k[1]))


def test_sort_override_and_pagination(db, admin):
    config = cfg("employee", ["employee_code", "date_of_joining"])
    p1 = run(db, admin, config, page=1, page_size=10, sort_override=[{"field": "date_of_joining", "direction": "desc"}])
    p2 = run(db, admin, config, page=2, page_size=10, sort_override=[{"field": "date_of_joining", "direction": "desc"}])
    assert len(p1.rows) == len(p2.rows) == 10
    assert p1.total_pages == -(-p1.total_rows // 10)
    assert p1.rows[-1]["date_of_joining"] >= p2.rows[0]["date_of_joining"]


def test_search(db, admin):
    res = run(db, admin, cfg("contractor", ["contractor_name", "contractor_code"]), search="kaveri")
    assert res.total_rows == 1 and "Kaveri" in res.rows[0]["contractor_name"]


def test_column_defaults_and_labels(db, admin):
    config = {"module": "contractor", "columns": [{"field": "contractor_name", "label": "Vendor"},
                                                  {"field": "gstin", "default_value": "N/A"}],
              "filters": {"type": "group", "logic": "AND", "conditions": [cond("gstin", "is_empty")]}}
    res = run(db, admin, config)
    assert res.columns[0].label == "Vendor"
    assert all(r["gstin"] == "N/A" for r in res.rows)


# ------------------------------------------------------------------ validation
@pytest.mark.parametrize("config,msg", [
    (cfg("employee", ["no_such_field"]), "Unknown field"),
    (cfg("nope", ["employee_code"]), "Unknown report module"),
    (cfg("employee", ["employee_code"], [cond("employee_name", "gt", "A")]), "not supported"),
    (cfg("employee", ["employee_code"], [cond("date_of_joining", "eq", "not-a-date")]), "not a valid date"),
    (cfg("employee", ["employee_code"], [cond("employee_status", "in", [])]), "at least one"),
    (cfg("employee", ["employee_code"], group_by=["employee_name"]), "cannot be used for grouping"),
    (cfg("employee", ["employee_code"], aggregations=[{"field": "employee_name", "function": "SUM"}]), "not allowed"),
    (cfg("employee", []), "at least one visible column"),
])
def test_validation_errors(db, admin, config, msg):
    with pytest.raises(ReportValidationError) as e:
        run(db, admin, config)
    assert msg.lower() in str(e.value).lower()
