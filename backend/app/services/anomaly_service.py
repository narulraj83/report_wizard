"""Rule-based data anomaly detection over CLMS data.

Every finding is computed from actual records inside the user's authorised scope and is presented as
a *review suggestion*, not as a confirmed legal violation.
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.security import CurrentUser
from app.models.clms import (
    Attendance,
    ComplianceRecord,
    Contractor,
    ContractorLicence,
    Employee,
    Payroll,
    Unit,
    Violation,
    WorkOrder,
)

DISCLAIMER = ("These findings are automated review suggestions derived from the data. They are not confirmed "
              "legal or statutory violations - verify each record before taking action.")
MAX_RECORDS = 25
MIN_BASIC_WAGE = 8000


def _scope(stmt, user: CurrentUser, unit_col=None, contractor_col=None):
    if user.unit_ids is not None and unit_col is not None:
        stmt = stmt.where(unit_col.in_(sorted(user.unit_ids) or [-1]))
    if user.contractor_ids is not None and contractor_col is not None:
        stmt = stmt.where(contractor_col.in_(sorted(user.contractor_ids) or [-1]))
    return stmt


def _finding(code, title, module, severity, reason, columns, records, total=None):
    return {
        "code": code, "title": title, "module": module, "severity": severity, "reason": reason,
        "count": total if total is not None else len(records),
        "columns": [{"key": k, "label": lbl} for k, lbl in columns], "records": records[:MAX_RECORDS],
    }


def _d(v):
    return v.isoformat() if isinstance(v, date) else v


# --------------------------------------------------------------------------- checks
def duplicate_employee_codes(db: Session, user: CurrentUser, today: date):
    sub = _scope(select(Employee.emp_code).group_by(Employee.emp_code).having(func.count() > 1),
                 user, Employee.unit_id, Employee.contractor_id)
    dup_codes = [r[0] for r in db.execute(sub)]
    if not dup_codes:
        return None
    rows = db.execute(_scope(
        select(Employee.emp_code, Employee.name, Contractor.name.label("contractor"), Unit.name.label("unit"), Employee.status)
        .join(Contractor, Contractor.id == Employee.contractor_id).join(Unit, Unit.id == Employee.unit_id)
        .where(Employee.emp_code.in_(dup_codes)).order_by(Employee.emp_code), user, Employee.unit_id, Employee.contractor_id)).all()
    recs = [{"employee_code": r[0], "employee_name": r[1], "contractor": r[2], "unit": r[3], "status": r[4]} for r in rows]
    return _finding("DUPLICATE_EMPLOYEE_CODE", "Duplicate employee codes", "employee", "high",
                    f"{len(dup_codes)} employee code(s) are assigned to more than one employee record. Duplicate codes "
                    "distort headcount, attendance and wage calculations.",
                    [("employee_code", "Employee Code"), ("employee_name", "Employee"), ("contractor", "Contractor"),
                     ("unit", "Unit"), ("status", "Status")], recs, total=len(recs))


def missing_contractor_details(db: Session, user: CurrentUser, today: date):
    stmt = _scope(select(Contractor).where(or_(Contractor.pan.is_(None), Contractor.gstin.is_(None),
                                               Contractor.mobile.is_(None), Contractor.email.is_(None),
                                               Contractor.pan == "", Contractor.gstin == "")),
                  user, Contractor.unit_id, Contractor.id)
    recs = []
    for c in db.scalars(stmt):
        missing = [n for n, v in (("PAN", c.pan), ("GSTIN", c.gstin), ("Mobile", c.mobile), ("Email", c.email)) if not v]
        recs.append({"contractor_code": c.code, "contractor": c.name, "status": c.status, "missing": ", ".join(missing)})
    if not recs:
        return None
    return _finding("MISSING_CONTRACTOR_DETAILS", "Missing contractor details", "contractor", "medium",
                    "Mandatory registration/contact details are blank for these contractors.",
                    [("contractor_code", "Code"), ("contractor", "Contractor"), ("status", "Status"),
                     ("missing", "Missing Details")], recs)


def expired_licences(db: Session, user: CurrentUser, today: date):
    stmt = _scope(
        select(Contractor.code, Contractor.name, Contractor.status, ContractorLicence.licence_number,
               ContractorLicence.expiry_date, ContractorLicence.renewal_status)
        .join(Contractor, Contractor.id == ContractorLicence.contractor_id)
        .where(ContractorLicence.is_current.is_(True), ContractorLicence.expiry_date < today)
        .order_by(ContractorLicence.expiry_date), user, Contractor.unit_id, Contractor.id)
    recs = [{"contractor_code": r[0], "contractor": r[1], "contractor_status": r[2], "licence_number": r[3],
             "expiry_date": _d(r[4]), "days_expired": (today - r[4]).days, "renewal_status": r[5]} for r in db.execute(stmt)]
    if not recs:
        return None
    active = sum(1 for r in recs if r["contractor_status"] == "Active")
    return _finding("EXPIRED_LICENCE", "Expired contractor licences", "contractor_licence", "high",
                    f"{len(recs)} current licence(s) have passed their expiry date ({active} belong to active contractors).",
                    [("contractor", "Contractor"), ("licence_number", "Licence"), ("expiry_date", "Expiry Date"),
                     ("days_expired", "Days Expired"), ("renewal_status", "Renewal Status"),
                     ("contractor_status", "Contractor Status")], recs)


def licences_expiring_unrenewed(db: Session, user: CurrentUser, today: date):
    stmt = _scope(
        select(Contractor.name, ContractorLicence.licence_number, ContractorLicence.expiry_date, ContractorLicence.renewal_status)
        .join(Contractor, Contractor.id == ContractorLicence.contractor_id)
        .where(ContractorLicence.is_current.is_(True), ContractorLicence.expiry_date.between(today, today + timedelta(days=30)),
               ContractorLicence.renewal_status == "Not Applied"), user, Contractor.unit_id, Contractor.id)
    recs = [{"contractor": r[0], "licence_number": r[1], "expiry_date": _d(r[2]), "days_remaining": (r[2] - today).days,
             "renewal_status": r[3]} for r in db.execute(stmt)]
    if not recs:
        return None
    return _finding("LICENCE_RENEWAL_NOT_APPLIED", "Licences expiring within 30 days without renewal", "contractor_licence",
                    "medium", "Renewal has not been applied for licences that expire within the next 30 days.",
                    [("contractor", "Contractor"), ("licence_number", "Licence"), ("expiry_date", "Expiry Date"),
                     ("days_remaining", "Days Remaining"), ("renewal_status", "Renewal Status")], recs)


def attendance_gaps(db: Session, user: CurrentUser, today: date, min_gap: int = 3):
    window_start = today - timedelta(days=30)
    emp_stmt = _scope(select(Employee.id, Employee.emp_code, Employee.name, Employee.doj, Contractor.name)
                      .join(Contractor, Contractor.id == Employee.contractor_id)
                      .where(Employee.status == "Active"), user, Employee.unit_id, Employee.contractor_id)
    emps = {r[0]: r for r in db.execute(emp_stmt)}
    if not emps:
        return None
    max_date = db.scalar(select(func.max(Attendance.shift_date)))
    if max_date is None:
        return None
    seen: dict[int, set] = defaultdict(set)
    for eid, d in db.execute(select(Attendance.employee_id, Attendance.shift_date)
                             .where(Attendance.shift_date >= window_start, Attendance.employee_id.in_(list(emps)))):
        seen[eid].add(d)
    recs = []
    for eid, (_id, code, name, doj, contractor) in emps.items():
        start = max(window_start, doj or window_start)
        d, run, best = start, 0, (0, None, None)
        run_start = None
        while d <= max_date:
            if d in seen[eid]:
                run = 0
            else:
                run += 1
                if run == 1:
                    run_start = d
                if run > best[0]:
                    best = (run, run_start, d)
            d += timedelta(days=1)
        if best[0] >= min_gap:
            recs.append({"employee_code": code, "employee_name": name, "contractor": contractor,
                         "gap_from": _d(best[1]), "gap_to": _d(best[2]), "missing_days": best[0]})
    if not recs:
        return None
    recs.sort(key=lambda r: -r["missing_days"])
    return _finding("ATTENDANCE_GAP", "Attendance gaps", "attendance", "medium",
                    f"Active employees with {min_gap}+ consecutive days without any attendance record (not even absent/leave) "
                    "in the last 30 days - punches may be missing or the employee may have left without exit processing.",
                    [("employee_code", "Employee Code"), ("employee_name", "Employee"), ("contractor", "Contractor"),
                     ("gap_from", "From"), ("gap_to", "To"), ("missing_days", "Missing Days")], recs)


def unusual_overtime(db: Session, user: CurrentUser, today: date):
    stmt = _scope(select(Attendance.ot_hours).join(Employee, Employee.id == Attendance.employee_id)
                  .where(Attendance.ot_hours > 0, Attendance.shift_date >= today - timedelta(days=60)),
                  user, Employee.unit_id, Employee.contractor_id)
    values = [r[0] for r in db.execute(stmt)]
    if len(values) < 10:
        return None
    mean, sd = statistics.mean(values), statistics.pstdev(values)
    threshold = round(max(mean + 3 * sd, 6.0), 1)
    rows = db.execute(_scope(
        select(Employee.emp_code, Employee.name, Contractor.name, Attendance.shift_date, Attendance.working_hours,
               Attendance.ot_hours)
        .join(Employee, Employee.id == Attendance.employee_id).join(Contractor, Contractor.id == Employee.contractor_id)
        .where(Attendance.ot_hours > threshold, Attendance.shift_date >= today - timedelta(days=60))
        .order_by(Attendance.ot_hours.desc()), user, Employee.unit_id, Employee.contractor_id)).all()
    recs = [{"employee_code": r[0], "employee_name": r[1], "contractor": r[2], "shift_date": _d(r[3]),
             "working_hours": r[4], "overtime_hours": r[5]} for r in rows]
    if not recs:
        return None
    return _finding("UNUSUAL_OVERTIME", "Unusual overtime values", "attendance", "high",
                    f"Overtime above {threshold} hours in a single day (statistical threshold: mean {mean:.1f}h + 3 x SD "
                    f"{sd:.1f}h, minimum 6h). Such values exceed normal limits and may indicate data-entry errors or "
                    "excessive working hours.",
                    [("employee_code", "Employee Code"), ("employee_name", "Employee"), ("contractor", "Contractor"),
                     ("shift_date", "Date"), ("working_hours", "Working Hrs"), ("overtime_hours", "OT Hrs")], recs)


def wage_discrepancies(db: Session, user: CurrentUser, today: date):
    stmt = _scope(
        select(Employee.emp_code, Employee.name, Contractor.name, Payroll.payroll_month, Payroll.basic, Payroll.vda,
               Payroll.hra, Payroll.gross, Payroll.pf, Payroll.esi, Payroll.net)
        .join(Employee, Employee.id == Payroll.employee_id).join(Contractor, Contractor.id == Employee.contractor_id)
        .where(or_(func.abs(Payroll.gross - (Payroll.basic + Payroll.vda + Payroll.hra)) > 1,
                   func.abs(Payroll.net - (Payroll.gross - Payroll.pf - Payroll.esi)) > 1,
                   Payroll.basic < MIN_BASIC_WAGE)), user, Employee.unit_id, Employee.contractor_id)
    recs = []
    for r in db.execute(stmt):
        basic, vda, hra, gross, pf, esi, net = (float(x) for x in r[4:11])
        issues = []
        if abs(gross - (basic + vda + hra)) > 1:
            issues.append(f"Gross {gross:,.0f} != Basic+VDA+HRA {basic + vda + hra:,.0f}")
        if abs(net - (gross - pf - esi)) > 1:
            issues.append(f"Net {net:,.0f} != Gross-PF-ESI {gross - pf - esi:,.0f}")
        if basic < MIN_BASIC_WAGE:
            issues.append(f"Basic {basic:,.0f} below minimum wage reference {MIN_BASIC_WAGE:,}")
        recs.append({"employee_code": r[0], "employee_name": r[1], "contractor": r[2], "payroll_month": r[3],
                     "net_salary": net, "issue": "; ".join(issues)})
    if not recs:
        return None
    return _finding("WAGE_DISCREPANCY", "Wage calculation discrepancies", "payroll", "high",
                    "Payroll rows whose components do not reconcile or whose basic wage is below the minimum-wage reference.",
                    [("employee_code", "Employee Code"), ("employee_name", "Employee"), ("contractor", "Contractor"),
                     ("payroll_month", "Month"), ("net_salary", "Net Salary"), ("issue", "Issue")], recs)


def missing_submissions(db: Session, user: CurrentUser, today: date):
    stmt = _scope(
        select(Contractor.name, Unit.name, ComplianceRecord.compliance_type, ComplianceRecord.period,
               ComplianceRecord.due_date, ComplianceRecord.compliance_status)
        .join(Contractor, Contractor.id == ComplianceRecord.contractor_id).join(Unit, Unit.id == ComplianceRecord.unit_id)
        .where(ComplianceRecord.submission_date.is_(None), ComplianceRecord.due_date < today)
        .order_by(ComplianceRecord.due_date), user, ComplianceRecord.unit_id, ComplianceRecord.contractor_id)
    recs = [{"contractor": r[0], "unit": r[1], "compliance_type": r[2], "period": r[3], "due_date": _d(r[4]),
             "days_overdue": (today - r[4]).days, "status": r[5]} for r in db.execute(stmt)]
    if not recs:
        return None
    return _finding("MISSING_SUBMISSION", "Missing statutory submissions", "compliance", "high",
                    "Statutory returns past their due date with no submission recorded.",
                    [("contractor", "Contractor"), ("unit", "Unit"), ("compliance_type", "Compliance"),
                     ("period", "Period"), ("due_date", "Due Date"), ("days_overdue", "Days Overdue")], recs)


def repeated_violations(db: Session, user: CurrentUser, today: date):
    stmt = _scope(
        select(Contractor.name, Violation.category, func.count().label("n"),
               func.sum(func.iif(Violation.closure_status != "Closed", 1, 0)).label("open_n"),
               func.max(Violation.identified_date))
        .select_from(Violation).join(Contractor, Contractor.id == Violation.contractor_id)
        .group_by(Contractor.name, Violation.category).having(func.count() >= 2)
        .order_by(func.count().desc()), user, Violation.unit_id, Violation.contractor_id)
    recs = [{"contractor": r[0], "violation_category": r[1], "occurrences": r[2], "open": r[3], "last_identified": _d(r[4])}
            for r in db.execute(stmt)]
    open_stmt = _scope(select(Contractor.name, func.count()).select_from(Violation)
                       .join(Contractor, Contractor.id == Violation.contractor_id)
                       .where(Violation.closure_status != "Closed").group_by(Contractor.name).having(func.count() > 5),
                       user, Violation.unit_id, Violation.contractor_id)
    for name, n in db.execute(open_stmt):
        recs.insert(0, {"contractor": name, "violation_category": "(all categories)", "occurrences": n, "open": n,
                        "last_identified": None})
    if not recs:
        return None
    return _finding("REPEATED_VIOLATION", "Repeated compliance violations", "violation", "medium",
                    "Contractors with the same violation category recorded more than once, or more than five open violations.",
                    [("contractor", "Contractor"), ("violation_category", "Category"), ("occurrences", "Occurrences"),
                     ("open", "Open"), ("last_identified", "Last Identified")], recs)


def excess_manpower(db: Session, user: CurrentUser, today: date):
    stmt = _scope(
        select(WorkOrder.wo_number, Contractor.name, WorkOrder.approved_manpower, func.count(Employee.id))
        .join(Contractor, Contractor.id == WorkOrder.contractor_id)
        .join(Employee, and_(Employee.work_order_id == WorkOrder.id, Employee.status == "Active"))
        .group_by(WorkOrder.id).having(func.count(Employee.id) > WorkOrder.approved_manpower),
        user, WorkOrder.unit_id, WorkOrder.contractor_id)
    recs = [{"work_order": r[0], "contractor": r[1], "approved": r[2], "deployed": r[3], "excess": r[3] - r[2]}
            for r in db.execute(stmt)]
    if not recs:
        return None
    return _finding("EXCESS_MANPOWER", "Deployment above approved manpower", "work_order", "medium",
                    "Active employees mapped to the work order exceed its approved manpower.",
                    [("work_order", "Work Order"), ("contractor", "Contractor"), ("approved", "Approved"),
                     ("deployed", "Deployed"), ("excess", "Excess")], recs)


def employees_of_inactive_contractors(db: Session, user: CurrentUser, today: date):
    stmt = _scope(
        select(Contractor.name, Contractor.status, func.count(Employee.id))
        .join(Contractor, Contractor.id == Employee.contractor_id)
        .where(Employee.status == "Active", Contractor.status != "Active")
        .group_by(Contractor.name, Contractor.status), user, Employee.unit_id, Employee.contractor_id)
    recs = [{"contractor": r[0], "contractor_status": r[1], "active_employees": r[2]} for r in db.execute(stmt)]
    if not recs:
        return None
    return _finding("INACTIVE_CONTRACTOR_DEPLOYMENT", "Active employees under non-active contractors", "employee", "high",
                    "Employees are still marked active although their contractor is suspended or inactive.",
                    [("contractor", "Contractor"), ("contractor_status", "Contractor Status"),
                     ("active_employees", "Active Employees")], recs)


CHECKS = {
    "employee": [duplicate_employee_codes, employees_of_inactive_contractors],
    "contractor": [missing_contractor_details, expired_licences],
    "contractor_licence": [expired_licences, licences_expiring_unrenewed],
    "attendance": [attendance_gaps, unusual_overtime],
    "payroll": [wage_discrepancies],
    "compliance": [missing_submissions],
    "violation": [repeated_violations],
    "work_order": [excess_manpower],
}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def detect(db: Session, user: CurrentUser, module: str | None = None, today: date | None = None) -> dict:
    today = today or date.today()
    if module and module in CHECKS:
        fns = CHECKS[module]
    else:
        fns = list(dict.fromkeys(fn for lst in CHECKS.values() for fn in lst))
    findings = []
    for fn in fns:
        try:
            res = fn(db, user, today)
        except Exception as exc:  # noqa: BLE001 - one failing check must not hide the others
            res = _finding(fn.__name__.upper(), f"Check failed: {fn.__name__}", module or "all", "low", str(exc), [], [])
        if res:
            findings.append(res)
    findings.sort(key=lambda f: (SEVERITY_ORDER.get(f["severity"], 9), -f["count"]))
    return {"generated_at": today.isoformat(), "module": module, "checks_run": len(fns), "disclaimer": DISCLAIMER,
            "anomalies": findings, "total_findings": sum(f["count"] for f in findings)}
