"""Seed the database with metadata, users, realistic CLMS sample data and demo report templates.

Sample data is generated relative to "today" so that expiry / overdue style reports always return
meaningful rows. The random generator is seeded, so runs on the same day are reproducible.
"""
from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    AppUser,
    Attendance,
    ComplianceRecord,
    Contractor,
    ContractorLicence,
    Department,
    Designation,
    Employee,
    LegalEntity,
    OrgGroup,
    Payroll,
    ReportCategory,
    ReportFieldMaster,
    ReportJoinMaster,
    ReportMaster,
    ReportModuleMaster,
    ReportSchedule,
    Unit,
    Violation,
    WorkOrder,
)
from app.schemas.report_config import ReportConfig
from app.services.metadata_service import registry
from app.utils.metadata_definitions import CATEGORIES, MODULES

FIRST = ["Arun", "Bala", "Chandran", "Dinesh", "Ezhil", "Ganesh", "Hari", "Ilango", "Jeeva", "Karthik", "Lokesh",
         "Murugan", "Naveen", "Prakash", "Rajesh", "Saravanan", "Senthil", "Tamil", "Vignesh", "Yuvaraj", "Anitha",
         "Bhavani", "Deepa", "Geetha", "Kavitha", "Lakshmi", "Meena", "Priya", "Revathi", "Selvi", "Suganya",
         "Vasanthi", "Ramesh", "Suresh", "Manoj", "Ajith", "Vijay", "Kumar", "Gopal", "Mani", "Ravi", "Sathish",
         "Pandi", "Muthu", "Velu", "Sekar", "Anand", "Babu"]
LAST = ["K", "M", "R", "S", "P", "V", "A", "N", "T", "G", "B", "C", "D", "L", "J"]

UNITS = [("MDU", "Madurai Plant", "Madurai", "Tamil Nadu", 1), ("TRY", "Trichy Plant", "Tiruchirappalli", "Tamil Nadu", 1),
         ("CHN", "Chennai - Sriperumbudur", "Chennai", "Tamil Nadu", 1), ("CBE", "Coimbatore Plant", "Coimbatore", "Tamil Nadu", 2),
         ("HSR", "Hosur Plant", "Hosur", "Tamil Nadu", 2), ("PUN", "Pune Plant", "Pune", "Maharashtra", 2)]
DEPARTMENTS = ["Production", "Maintenance", "Quality", "Stores", "Housekeeping", "Security", "Canteen", "Logistics",
               "Utilities", "Assembly"]
DESIGNATIONS = [("Helper", "Unskilled"), ("Machine Operator", "Semi-Skilled"), ("Fitter", "Skilled"),
                ("Electrician", "Skilled"), ("Welder", "Skilled"), ("Supervisor", "Highly Skilled"),
                ("Security Guard", "Unskilled"), ("Housekeeper", "Unskilled"), ("Forklift Operator", "Semi-Skilled"),
                ("Quality Inspector", "Skilled")]
CONTRACTORS = [
    ("Sri Murugan Manpower Services", 0, "Production"), ("Lakshmi Enterprises", 0, "Assembly"),
    ("Kaveri Facility Services", 1, "Housekeeping"), ("Vetri Labour Contractors", 1, "Production"),
    ("Annai Industrial Services", 2, "Maintenance"), ("Sakthi Engineering Works", 2, "Maintenance"),
    ("Raja Security Services", 0, "Security"), ("Green Clean Housekeeping", 3, "Housekeeping"),
    ("Pandian Logistics", 1, "Logistics"), ("Meenakshi Manpower Agency", 0, "Stores"),
    ("Deccan Staffing Solutions", 5, "Production"), ("Chola Technical Services", 4, "Utilities"),
    ("Sai Ganesh Contractors", 4, "Assembly"), ("Kongu Labour Services", 3, "Production"),
]
DEPT_DESIGNATIONS = {
    "Production": ["Helper", "Machine Operator", "Supervisor", "Forklift Operator"],
    "Assembly": ["Helper", "Machine Operator", "Fitter", "Supervisor"],
    "Maintenance": ["Fitter", "Electrician", "Welder", "Helper"],
    "Housekeeping": ["Housekeeper", "Supervisor"], "Security": ["Security Guard", "Supervisor"],
    "Logistics": ["Forklift Operator", "Helper"], "Stores": ["Helper", "Forklift Operator"],
    "Utilities": ["Electrician", "Fitter"], "Quality": ["Quality Inspector"], "Canteen": ["Helper"],
}
BASIC_BY_SKILL = {"Unskilled": 11800, "Semi-Skilled": 13200, "Skilled": 14900, "Highly Skilled": 18500}
COMPLIANCE_TYPES = ["PF ECR Filing", "ESI Return", "Wage Register (Form XVII)", "Muster Roll (Form XVI)", "Professional Tax"]
VIOLATIONS = [
    ("Wage Delay", "Wages paid after the 7th of the month", "High", 8, "Release pending wages and submit proof"),
    ("PF Non-remittance", "PF contribution not remitted for the month", "Critical", 10, "Remit PF with interest"),
    ("Safety - PPE", "Workers found without safety shoes/helmets", "Medium", 5, "Issue PPE and conduct toolbox talk"),
    ("Overtime Limit Exceeded", "Overtime beyond 50 hours in a quarter", "High", 7, "Re-plan shifts and add manpower"),
    ("Licence Expired", "Contract labour licence expired", "Critical", 10, "Apply for licence renewal immediately"),
    ("Register Not Maintained", "Statutory registers not updated", "Low", 3, "Update registers and get them verified"),
    ("Excess Manpower", "Deployment exceeds approved manpower", "Medium", 5, "Reduce deployment or amend work order"),
    ("ESI Non-compliance", "ESI challan not produced", "High", 7, "Submit ESI challan"),
]


def _month_add(d: date, n: int) -> date:
    m = d.month - 1 + n
    return date(d.year + m // 12, m % 12 + 1, 1)


# --------------------------------------------------------------------------- metadata
def seed_metadata(db: Session) -> None:
    for i, (code, name, desc) in enumerate(CATEGORIES):
        if not db.scalar(select(ReportCategory).where(ReportCategory.code == code)):
            db.add(ReportCategory(code=code, name=name, description=desc, display_order=i))
    for order, m in enumerate(MODULES):
        mod = db.scalar(select(ReportModuleMaster).where(ReportModuleMaster.module_key == m["module_key"]))
        if mod is None:
            mod = ReportModuleMaster(module_key=m["module_key"])
            db.add(mod)
        for k in ("name", "description", "base_table", "base_alias", "scope_unit_field", "scope_contractor_field", "icon"):
            setattr(mod, k, m[k])
        mod.display_order = order
        db.flush()
        existing_f = {f.field_key: f for f in db.scalars(select(ReportFieldMaster).where(ReportFieldMaster.module_id == mod.id))}
        for i, fd in enumerate(m["fields"]):
            fr = existing_f.get(fd["field_key"]) or ReportFieldMaster(module_id=mod.id, field_key=fd["field_key"])
            for k, v in fd.items():
                setattr(fr, k, v)
            fr.display_order = i
            db.add(fr)
        existing_j = {j.alias: j for j in db.scalars(select(ReportJoinMaster).where(ReportJoinMaster.module_id == mod.id))}
        for jd in m["joins"]:
            jr = existing_j.get(jd["alias"]) or ReportJoinMaster(module_id=mod.id, alias=jd["alias"])
            for k, v in jd.items():
                setattr(jr, k, v)
            db.add(jr)
    db.commit()
    registry.invalidate()


# --------------------------------------------------------------------------- business data
def seed_business_data(db: Session, today: date) -> dict:
    rnd = random.Random(20261218)
    grp = OrgGroup(code="SUN", name="Sunrise Industries Group")
    db.add(grp)
    db.flush()
    les = [LegalEntity(code="SMPL", name="Sunrise Manufacturing Pvt Ltd", group_id=grp.id),
           LegalEntity(code="SACL", name="Sunrise Auto Components Ltd", group_id=grp.id)]
    db.add_all(les)
    db.flush()
    units = []
    for code, name, city, state, le in UNITS:
        u = Unit(code=code, name=name, city=city, state=state, legal_entity_id=les[le - 1].id)
        units.append(u)
    db.add_all(units)
    depts = {n: Department(code=n[:4].upper(), name=n) for n in DEPARTMENTS}
    desigs = {n: Designation(code=f"DG{i + 1:02d}", name=n, skill_level=s) for i, (n, s) in enumerate(DESIGNATIONS)}
    db.add_all(list(depts.values()) + list(desigs.values()))
    db.flush()

    # Contractors and licences
    contractors: list[Contractor] = []
    licence_offsets = [-25, 12, 140, 26, 95, -8, 210, 18, 55, 300, 44, 175, 365, 80]
    for i, (name, ui, _d) in enumerate(CONTRACTORS):
        status = "Active"
        if i == 10:
            status = "Suspended"
        if i == 13:
            status = "Inactive"
        pan = f"{''.join(rnd.choice('ABCDEFGHJKLMNPRSTUVWXYZ') for _ in range(3))}P{name[0]}{rnd.randint(1000, 9999)}{rnd.choice('ABCDEFGH')}"
        c = Contractor(
            code=f"CON{i + 1:03d}", name=name, pan=None if i == 8 else pan,
            gstin=None if i in (8, 12) else f"33{pan}1Z{rnd.randint(1, 9)}",
            address=f"{rnd.randint(1, 250)}, {rnd.choice(['Anna Nagar', 'KK Nagar', 'Gandhi Road', 'Bypass Road', 'Industrial Estate'])}, {units[ui].city}",
            contact_person=f"{rnd.choice(FIRST)} {rnd.choice(LAST)}", mobile=None if i == 12 else f"9{rnd.randint(100000000, 999999999)}",
            email=f"contact@{name.split()[0].lower()}{i}.in", status=status,
            registration_date=today - timedelta(days=rnd.randint(400, 2600)), unit_id=units[ui].id,
        )
        contractors.append(c)
    db.add_all(contractors)
    db.flush()
    for i, c in enumerate(contractors):
        expiry = today + timedelta(days=licence_offsets[i])
        issue = expiry - timedelta(days=365)
        renewal = "Not Applied"
        if licence_offsets[i] < 0:
            renewal = "Applied" if i == 5 else "Not Applied"
        elif licence_offsets[i] <= 30:
            renewal = rnd.choice(["Applied", "Under Review", "Not Applied"])
        db.add(ContractorLicence(contractor_id=c.id, licence_number=f"CLRA/{units[0].code if i % 2 else 'TN'}/{2021 + i % 5}/{1000 + i}",
                                 licence_type="Form VI - Contract Labour Licence", issue_date=issue, expiry_date=expiry,
                                 renewal_status=renewal, renewal_date=(today - timedelta(days=5)) if renewal == "Applied" else None,
                                 is_current=True))
        db.add(ContractorLicence(contractor_id=c.id, licence_number=f"CLRA/OLD/{2019 + i % 3}/{500 + i}",
                                 licence_type="Form VI - Contract Labour Licence", issue_date=issue - timedelta(days=365),
                                 expiry_date=issue - timedelta(days=1), renewal_status="Renewed", renewal_date=issue,
                                 is_current=False))
        if i % 4 == 0:
            db.add(ContractorLicence(contractor_id=c.id, licence_number=f"BOCW/{3000 + i}", licence_type="BOCW Registration",
                                     issue_date=today - timedelta(days=200), expiry_date=today + timedelta(days=165 - i * 3),
                                     renewal_status="Not Applied", is_current=False))

    # Work orders
    work_orders: list[WorkOrder] = []
    wo_no = 1
    for i, (name, ui, dept) in enumerate(CONTRACTORS):
        c = contractors[i]
        for k in range(2 if i % 3 else 3):
            unit = units[ui] if k == 0 else units[(ui + k) % len(units)]
            start = today - timedelta(days=rnd.randint(120, 600))
            end = today + timedelta(days=rnd.choice([-20, 15, 35, 50, 90, 150, 240, 330]))
            status = "Active" if end >= today else "Expired"
            if c.status == "Inactive":
                status = "Completed"
            d = depts[dept] if k == 0 else depts[rnd.choice(DEPARTMENTS)]
            wo = WorkOrder(wo_number=f"WO/{today.year}/{wo_no:04d}", wo_date=start - timedelta(days=10),
                           contractor_id=c.id, unit_id=unit.id, department_id=d.id, start_date=start, end_date=end,
                           approved_manpower=rnd.choice([10, 15, 20, 25, 30, 40]),
                           wo_value=round(rnd.uniform(8, 95) * 100000, 2), status=status)
            wo_no += 1
            work_orders.append(wo)
    db.add_all(work_orders)
    db.flush()

    # Employees
    employees: list[Employee] = []
    emp_no = 1
    for wo in work_orders:
        c = next(x for x in contractors if x.id == wo.contractor_id)
        dept_name = next(n for n, d in depts.items() if d.id == wo.department_id)
        n_emp = max(4, int(wo.approved_manpower * rnd.uniform(0.45, 0.8)))
        if wo.wo_number.endswith("0003"):
            n_emp = wo.approved_manpower + 4  # excess manpower
        for _ in range(n_emp):
            desig_name = rnd.choice(DEPT_DESIGNATIONS.get(dept_name, ["Helper"]))
            status = "Active"
            if c.status == "Inactive" or wo.status == "Completed":
                status = rnd.choice(["Inactive", "Resigned"])
            elif rnd.random() < 0.07:
                status = rnd.choice(["Resigned", "Inactive", "Terminated"])
            gender = "Female" if rnd.random() < 0.22 else "Male"
            employees.append(Employee(
                emp_code=f"E{emp_no:05d}", name=f"{rnd.choice(FIRST)} {rnd.choice(LAST)}", gender=gender,
                dob=today - timedelta(days=rnd.randint(19 * 365, 52 * 365)),
                doj=max(wo.start_date, today - timedelta(days=rnd.randint(20, 900))),
                department_id=wo.department_id, designation_id=desigs[desig_name].id, contractor_id=c.id,
                unit_id=wo.unit_id, work_order_id=wo.id, status=status, category=desigs[desig_name].skill_level,
                uan=f"10{rnd.randint(1000000000, 9999999999)}"[:12], mobile=f"9{rnd.randint(100000000, 999999999)}",
            ))
            emp_no += 1
    # duplicate employee codes (legacy import issue) + a missing-department record
    employees[5].emp_code = employees[4].emp_code
    employees[40].emp_code = employees[39].emp_code
    employees[77].department_id = None
    db.add_all(employees)
    db.flush()

    # Attendance: from the 1st of the previous month until yesterday
    start = _month_add(today.replace(day=1), -1)
    days = [(start + timedelta(days=i)) for i in range((today - start).days)]
    shifts = {"A": (6, 0), "B": (14, 0), "C": (22, 0), "G": (9, 0)}
    active = [e for e in employees if e.status == "Active"]
    gap_emps = {e.id for e in rnd.sample(active, 6)}
    ot_outliers = {e.id for e in rnd.sample(active, 4)}
    rows = []
    for e in active:
        shift = rnd.choice(list(shifts))
        for d in days:
            if d < e.doj:
                continue
            if e.id in gap_emps and 9 <= (today - d).days <= 14:
                continue  # missing punches -> attendance gap
            if d.weekday() == 6:
                rows.append(dict(employee_id=e.id, shift_date=d, shift=shift, punch_in=None, punch_out=None,
                                 working_hours=0, ot_hours=0, status="Week Off"))
                continue
            r = rnd.random()
            if r < 0.05:
                rows.append(dict(employee_id=e.id, shift_date=d, shift=shift, punch_in=None, punch_out=None,
                                 working_hours=0, ot_hours=0, status="Absent"))
                continue
            if r < 0.08:
                rows.append(dict(employee_id=e.id, shift_date=d, shift=shift, punch_in=None, punch_out=None,
                                 working_hours=0, ot_hours=0, status="Leave"))
                continue
            h, m = shifts[shift]
            pin = datetime.combine(d, time(h, m)) + timedelta(minutes=rnd.randint(-12, 18))
            half = r < 0.11
            work = round(rnd.uniform(3.8, 4.6), 2) if half else round(rnd.uniform(7.6, 8.4), 2)
            ot = 0.0
            if not half and rnd.random() < 0.3:
                ot = round(rnd.choice([1, 1.5, 2, 2.5, 3, 4]), 2)
            if e.id in ot_outliers and rnd.random() < 0.35:
                ot = round(rnd.uniform(8, 12), 1)
            pout = pin + timedelta(hours=work + ot)
            rows.append(dict(employee_id=e.id, shift_date=d, shift=shift, punch_in=pin, punch_out=pout,
                             working_hours=work, ot_hours=ot, status="Half Day" if half else "Present"))
    db.execute(Attendance.__table__.insert(), rows)

    # Payroll: last 6 completed months
    pay_rows = []
    latest = _month_add(today.replace(day=1), -1)
    for back in range(6, 0, -1):
        mstart = _month_add(today.replace(day=1), -back)
        month = mstart.strftime("%Y-%m")
        for e in employees:
            if e.doj and e.doj > mstart + timedelta(days=27):
                continue
            if e.status != "Active" and back <= 2:
                continue
            skill = e.category or "Unskilled"
            basic = round(BASIC_BY_SKILL[skill] * rnd.uniform(0.97, 1.06), 0)
            vda = round(basic * 0.22, 0)
            hra = round(basic * 0.05, 0)
            gross = basic + vda + hra
            pf = round(min(basic + vda, 15000) * 0.12, 0)
            esi = round(gross * 0.0075, 0) if gross <= 21000 else 0
            net = gross - pf - esi
            status = "Paid"
            if mstart == latest:
                status = rnd.choices(["Paid", "Pending", "On Hold"], [0.7, 0.25, 0.05])[0]
            pay_rows.append(dict(employee_id=e.id, payroll_month=month, basic=basic, vda=vda, hra=hra, gross=gross,
                                 pf=pf, esi=esi, net=net, payment_status=status))
    # wage discrepancies for anomaly detection
    for idx in (11, 230, 517):
        if idx < len(pay_rows):
            pay_rows[idx]["net"] = pay_rows[idx]["net"] + 1500
    if len(pay_rows) > 300:
        pay_rows[300]["basic"] = 4200  # far below minimum wage
        pay_rows[300]["gross"] = 4200 + pay_rows[300]["vda"] + pay_rows[300]["hra"]
    db.execute(Payroll.__table__.insert(), pay_rows)

    # Statutory compliance: last 6 periods
    comp_rows = []
    for back in range(6, 0, -1):
        pstart = _month_add(today.replace(day=1), -back)
        due = _month_add(pstart, 1).replace(day=15)
        for c in contractors:
            if c.status == "Inactive":
                continue
            for ct in COMPLIANCE_TYPES:
                submitted = None
                status = "Submitted"
                verification = "Verified"
                violation = "None"
                if due >= today:
                    roll = rnd.random()
                    if roll < 0.5:
                        status, verification = "Pending", "Pending"
                    else:
                        submitted = due - timedelta(days=rnd.randint(1, 6))
                        verification = "Pending"
                elif rnd.random() < (0.18 if c.id in (contractors[3].id, contractors[10].id) else 0.04):
                    status, verification, violation = "Overdue", "Pending", "Violation"
                else:
                    late = rnd.random() < 0.12
                    submitted = due + timedelta(days=rnd.randint(1, 12)) if late else due - timedelta(days=rnd.randint(0, 8))
                    if submitted > today:
                        submitted = today
                    violation = "Under Review" if late else "None"
                comp_rows.append(dict(contractor_id=c.id, unit_id=c.unit_id, compliance_type=ct,
                                      period=pstart.strftime("%Y-%m"), due_date=due, submission_date=submitted,
                                      verification_status=verification, compliance_status=status,
                                      violation_status=violation))
    db.execute(ComplianceRecord.__table__.insert(), comp_rows)

    # Violations
    vio_rows = []
    heavy = {contractors[3].id: 7, contractors[10].id: 6, contractors[0].id: 3}
    for c in contractors:
        n = heavy.get(c.id, rnd.randint(0, 3))
        for k in range(n):
            cat, desc, sev, pts, action = rnd.choice(VIOLATIONS)
            ident = today - timedelta(days=rnd.randint(3, 160))
            closure = "Open" if c.id in heavy and k < n - 1 else rnd.choice(["Open", "In Progress", "Closed", "Closed"])
            vio_rows.append(dict(contractor_id=c.id, unit_id=c.unit_id, category=cat, description=desc, severity=sev,
                                 points=pts, identified_date=ident, due_date=ident + timedelta(days=30),
                                 corrective_action=action, closure_status=closure))
    db.execute(Violation.__table__.insert(), vio_rows)
    db.commit()
    return {"units": units, "legal_entities": les, "contractors": contractors}


# --------------------------------------------------------------------------- users
def seed_users(db: Session, units: list[Unit], les: list[LegalEntity]) -> dict[str, AppUser]:
    specs = [
        ("admin", "System Administrator", "Admin@123", "ADMIN", "ALL", []),
        ("designer", "Report Designer", "Designer@123", "REPORT_DESIGNER", "ALL", []),
        ("madurai.manager", "Madurai Unit Manager", "Manager@123", "MANAGER", "UNIT", [units[0].id]),
        ("viewer", "Compliance Viewer", "Viewer@123", "VIEWER", "LEGAL_ENTITY", [les[0].id]),
    ]
    out = {}
    for username, name, pwd, role, scope, ids in specs:
        u = db.scalar(select(AppUser).where(AppUser.username == username))
        if u is None:
            u = AppUser(username=username, full_name=name, email=f"{username}@clms.local",
                        password_hash=hash_password(pwd), role=role, scope_level=scope, scope_ids=ids)
            db.add(u)
        out[username] = u
    db.commit()
    return out


# --------------------------------------------------------------------------- demo templates
def C(field, **kw):
    return {"field": field, **kw}


def cond(field, op, value=None, value2=None):
    return {"type": "condition", "field": field, "operator": op, "value": value, "value2": value2}


DEMO_REPORTS = [
    ("Contractor Employee Details", "WORKFORCE", "Active employees listed contractor-wise with designation and unit.", {
        "module": "employee", "report_type": "GROUPED",
        "columns": [C("employee_code"), C("employee_name"), C("designation_name"), C("department_name"), C("unit_name"),
                    C("date_of_joining"), C("employee_status")],
        "filters": {"type": "group", "logic": "AND", "conditions": [cond("employee_status", "eq", "Active")]},
        "group_by": ["contractor_name"], "sort": [{"field": "employee_name", "direction": "asc"}],
        "aggregations": [{"field": "*", "function": "COUNT", "label": "Employees"}],
    }),
    ("Contractor Licence Expiry", "CONTRACTOR", "Current licences expired or expiring within the next 60 days.", {
        "module": "contractor_licence", "report_type": "TABULAR",
        "columns": [C("contractor_code"), C("contractor_name"), C("licence_number"), C("licence_type"),
                    C("licence_expiry_date"), C("days_remaining"), C("renewal_status"), C("licence_status")],
        "filters": {"type": "group", "logic": "AND", "conditions": [
            cond("is_current", "eq", True), cond("licence_expiry_date", "lte", "@today+60")]},
        "sort": [{"field": "licence_expiry_date", "direction": "asc"}],
    }),
    ("Unit-wise Manpower Summary", "WORKFORCE", "Active headcount and contractor count per unit.", {
        "module": "employee", "report_type": "SUMMARY", "group_by": ["unit_name"],
        "filters": {"type": "group", "logic": "AND", "conditions": [cond("employee_status", "eq", "Active")]},
        "aggregations": [{"field": "*", "function": "COUNT", "label": "Employees"},
                         {"field": "contractor_name", "function": "COUNT_DISTINCT", "label": "Contractors"}],
        "sort": [{"field": "count__all", "direction": "desc"}],
        "chart": {"type": "bar", "x_field": "unit_name", "y_fields": ["count__all"]},
    }),
    ("Department-wise Employee Summary", "WORKFORCE", "Active employees by department.", {
        "module": "employee", "report_type": "SUMMARY", "group_by": ["department_name"],
        "filters": {"type": "group", "logic": "AND", "conditions": [cond("employee_status", "eq", "Active")]},
        "aggregations": [{"field": "*", "function": "COUNT", "label": "Employees"},
                         {"field": "age", "function": "AVG", "label": "Average Age"}],
        "sort": [{"field": "count__all", "direction": "desc"}],
        "chart": {"type": "pie", "x_field": "department_name", "y_fields": ["count__all"]},
    }),
    ("Daily Attendance Summary", "ATTENDANCE", "Attendance status counts for the last 7 days.", {
        "module": "attendance", "report_type": "SUMMARY", "group_by": ["shift_date", "attendance_status"],
        "filters": {"type": "group", "logic": "AND", "conditions": [
            cond("shift_date", "between", "@today-7", "@today")]},
        "aggregations": [{"field": "*", "function": "COUNT", "label": "Records"},
                         {"field": "working_hours", "function": "SUM", "label": "Working Hours"},
                         {"field": "overtime_hours", "function": "SUM", "label": "OT Hours"}],
        "sort": [{"field": "shift_date", "direction": "desc"}],
    }),
    ("Monthly Attendance Summary", "ATTENDANCE", "Month and contractor-wise manpower, working and overtime hours.", {
        "module": "attendance", "report_type": "SUMMARY", "group_by": ["attendance_month", "contractor_name"],
        "filters": {"type": "group", "logic": "AND", "conditions": [
            cond("attendance_status", "in", ["Present", "Half Day"])]},
        "aggregations": [{"field": "employee_code", "function": "COUNT_DISTINCT", "label": "Employees"},
                         {"field": "*", "function": "COUNT", "label": "Man-days"},
                         {"field": "working_hours", "function": "SUM", "label": "Working Hours"},
                         {"field": "overtime_hours", "function": "SUM", "label": "OT Hours"}],
    }),
    ("Overtime Analysis", "ATTENDANCE", "Shifts with more than 2 overtime hours, grouped by contractor.", {
        "module": "attendance", "report_type": "GROUPED",
        "columns": [C("employee_code"), C("employee_name"), C("unit_name"), C("shift_date"), C("shift"),
                    C("working_hours"), C("overtime_hours")],
        "filters": {"type": "group", "logic": "AND", "conditions": [cond("overtime_hours", "gt", 2)]},
        "group_by": ["contractor_name"], "sort": [{"field": "overtime_hours", "direction": "desc"}],
        "aggregations": [{"field": "overtime_hours", "function": "SUM", "label": "Total OT"},
                         {"field": "overtime_hours", "function": "MAX", "label": "Max OT"}],
    }),
    ("Contractor-wise Wage Summary", "PAYROLL", "Previous month wages and statutory deductions by contractor.", {
        "module": "payroll", "report_type": "SUMMARY", "group_by": ["contractor_name"],
        "filters": {"type": "group", "logic": "AND", "conditions": [cond("payroll_month", "eq", "@prev_month")]},
        "aggregations": [{"field": "employee_code", "function": "COUNT_DISTINCT", "label": "Employees"},
                         {"field": "gross_salary", "function": "SUM", "label": "Gross"},
                         {"field": "pf", "function": "SUM", "label": "PF"}, {"field": "esi", "function": "SUM", "label": "ESI"},
                         {"field": "net_salary", "function": "SUM", "label": "Net Pay"}],
        "sort": [{"field": "sum__net_salary", "direction": "desc"}],
        "chart": {"type": "bar", "x_field": "contractor_name", "y_fields": ["sum__gross_salary", "sum__net_salary"]},
    }),
    ("Pending Compliance Report", "COMPLIANCE", "Statutory submissions that are pending or overdue.", {
        "module": "compliance", "report_type": "GROUPED",
        "columns": [C("unit_name"), C("compliance_type"), C("compliance_period"), C("due_date"), C("days_overdue"),
                    C("verification_status"), C("compliance_status")],
        "filters": {"type": "group", "logic": "AND", "conditions": [
            cond("compliance_status", "in", ["Pending", "Overdue"])]},
        "group_by": ["contractor_name"], "sort": [{"field": "due_date", "direction": "asc"}],
        "aggregations": [{"field": "*", "function": "COUNT", "label": "Pending Items"}],
    }),
    ("Statutory Violation Report", "COMPLIANCE", "Open and in-progress violations by contractor.", {
        "module": "violation", "report_type": "GROUPED",
        "columns": [C("unit_name"), C("violation_category"), C("severity"), C("violation_points"), C("identified_date"),
                    C("days_open"), C("corrective_action"), C("closure_status")],
        "filters": {"type": "group", "logic": "AND", "conditions": [cond("closure_status", "neq", "Closed")]},
        "group_by": ["contractor_name"], "sort": [{"field": "violation_points", "direction": "desc"}],
        "aggregations": [{"field": "*", "function": "COUNT", "label": "Violations"},
                         {"field": "violation_points", "function": "SUM", "label": "Points"}],
    }),
    ("Work Order Expiry Report", "OPERATIONS", "Active work orders ending within the next 60 days.", {
        "module": "work_order", "report_type": "TABULAR",
        "columns": [C("work_order_number"), C("contractor_name"), C("unit_name"), C("department_name"), C("start_date"),
                    C("end_date"), C("days_to_expiry"), C("approved_manpower"), C("work_order_value"),
                    C("work_order_status")],
        "filters": {"type": "group", "logic": "AND", "conditions": [
            cond("end_date", "between", "@today", "@today+60"), cond("work_order_status", "eq", "Active")]},
        "sort": [{"field": "end_date", "direction": "asc"}],
        "aggregations": [{"field": "work_order_value", "function": "SUM", "label": "Total Value"}],
    }),
    ("Contractor Performance Report", "CONTRACTOR", "Violation count, points and severity profile per contractor.", {
        "module": "violation", "report_type": "SUMMARY", "group_by": ["contractor_name"],
        "aggregations": [{"field": "*", "function": "COUNT", "label": "Violations"},
                         {"field": "violation_points", "function": "SUM", "label": "Total Points"},
                         {"field": "days_open", "function": "AVG", "label": "Avg Days Open"},
                         {"field": "violation_category", "function": "COUNT_DISTINCT", "label": "Categories"}],
        "sort": [{"field": "sum__violation_points", "direction": "desc"}],
        "chart": {"type": "bar", "x_field": "contractor_name", "y_fields": ["sum__violation_points"]},
    }),
]


def seed_reports(db: Session, users: dict[str, AppUser], today: date) -> None:
    from app.services.report_service import sync_mappings

    cats = {c.code: c for c in db.scalars(select(ReportCategory))}
    admin = users["admin"]
    created = []
    for name, cat, desc, cfg in DEMO_REPORTS:
        if db.scalar(select(ReportMaster).where(ReportMaster.name == name, ReportMaster.is_template.is_(True))):
            continue
        config = ReportConfig.model_validate(cfg)
        module = registry.get(db, config.module)
        r = ReportMaster(name=name, description=desc, category_id=cats[cat].id, module_id=module.id,
                         report_type=config.report_type, visibility="PUBLIC", owner_id=admin.id,
                         config_json=config.model_dump(mode="json"), is_template=True, created_by=admin.id,
                         modified_by=admin.id)
        db.add(r)
        db.flush()
        sync_mappings(db, r, config, module, admin.id)
        created.append(r)
    db.commit()

    # A private report and a shared report owned by the designer, plus a schedule
    designer = users["designer"]
    if not db.scalar(select(ReportMaster).where(ReportMaster.owner_id == designer.id)):
        cfg = ReportConfig.model_validate({
            "module": "employee", "report_type": "TABULAR",
            "columns": [C("employee_code"), C("employee_name"), C("contractor_name"), C("unit_name"), C("date_of_joining")],
            "filters": {"type": "group", "logic": "AND", "conditions": [
                cond("unit_name", "eq", "Trichy Plant"), cond("date_of_joining", "gte", "@year_start")]},
            "sort": [{"field": "date_of_joining", "direction": "desc"}],
        })
        mod = registry.get(db, "employee")
        r = ReportMaster(name="Trichy New Joiners (This Year)", description="Employees who joined the Trichy plant this year",
                         category_id=cats["WORKFORCE"].id, module_id=mod.id, report_type="TABULAR", visibility="SHARED",
                         owner_id=designer.id, config_json=cfg.model_dump(mode="json"), created_by=designer.id)
        db.add(r)
        db.flush()
        sync_mappings(db, r, cfg, mod, designer.id)
        from app.models.report import ReportUserPermission

        db.add(ReportUserPermission(report_id=r.id, user_id=users["madurai.manager"].id, can_view=True,
                                    can_execute=True, can_export=True, created_by=designer.id))
        db.commit()

    expiry = db.scalar(select(ReportMaster).where(ReportMaster.name == "Contractor Licence Expiry"))
    if expiry and not db.scalar(select(ReportSchedule).where(ReportSchedule.report_id == expiry.id)):
        from app.services.scheduler_service import compute_next_run

        s = ReportSchedule(report_id=expiry.id, owner_id=admin.id, name="Weekly licence expiry alert",
                           frequency="WEEKLY", time_of_day="08:00", day_of_week=0, export_format="xlsx",
                           recipients=["compliance@clms.local"], max_retries=2, created_by=admin.id)
        s.next_run_at = compute_next_run(s, datetime.now())
        db.add(s)
        db.commit()


def seed_history(db: Session, users: dict[str, AppUser]) -> None:
    """Execute the templates once so the dashboard/history have real data."""
    from app.core.security import build_current_user
    from app.services.report_service import log_execution, run_report

    if db.scalar(select(ReportMaster.id).where(ReportMaster.execution_count > 0)):
        return
    for uname in ("admin", "designer", "madurai.manager"):
        cu = build_current_user(db, users[uname])
        for r in db.scalars(select(ReportMaster).where(ReportMaster.is_template.is_(True))).all():
            if uname != "admin" and r.id % 3:
                continue
            cfg = ReportConfig.model_validate(r.config_json)
            started = datetime.now()
            res = run_report(db, cfg, cu, page=1, page_size=50)
            log_execution(db, user_id=cu.id, execution_type="EXECUTE", status="SUCCESS", report=r, config=cfg,
                          row_count=res.total_rows, duration_ms=res.execution_ms, started_at=started)


def reset_business_data(db: Session) -> None:
    for model in (Violation, ComplianceRecord, Payroll, Attendance, Employee, WorkOrder, ContractorLicence,
                  Contractor, Designation, Department, Unit, LegalEntity, OrgGroup):
        db.execute(delete(model))
    db.commit()


def seed_all(db: Session, today: date | None = None, with_history: bool = True) -> None:
    today = today or date.today()
    seed_metadata(db)
    if db.scalar(select(OrgGroup.id)) is None:
        data = seed_business_data(db, today)
        units, les = data["units"], data["legal_entities"]
    else:
        units = list(db.scalars(select(Unit).order_by(Unit.id)))
        les = list(db.scalars(select(LegalEntity).order_by(LegalEntity.id)))
    users = seed_users(db, units, les)
    seed_reports(db, users, today)
    if with_history:
        seed_history(db, users)
