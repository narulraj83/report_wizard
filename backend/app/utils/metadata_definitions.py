"""Seed definitions for the metadata registry (report_module_master / field / join tables).

Business fields are mapped to physical (alias, column) pairs or to an approved computed
expression key from app.services.query_builder.COMPUTED_EXPRESSIONS. Administrators can extend the
registry at runtime through the Administration API without touching the query engine.
"""
from __future__ import annotations

STATUS_ACTIVE = ["Active", "Inactive", "Suspended", "Blacklisted"]
EMP_STATUS = ["Active", "Inactive", "Resigned", "Terminated"]
LIC_STATUS = ["Valid", "Expiring Soon", "Expired", "No Licence"]


def f(key, name, alias, column, dtype="string", cat="General", *, expr=None, filt=True, sort=True,
      group=False, agg=False, sensitive=False, default=False, lookup=None, fmt=None, width=None,
      align=None, synonyms="", desc=None):
    if align is None:
        align = "right" if dtype in ("integer", "decimal") else ("center" if dtype in ("date", "datetime") else "left")
    if fmt is None:
        fmt = {"date": "date", "datetime": "datetime", "decimal": "number", "integer": "integer"}.get(dtype)
    return dict(
        field_key=key, display_name=name, table_alias=alias, column_name=column, expression_key=expr,
        data_type=dtype, field_category=cat, is_filterable=filt, is_sortable=sort, is_groupable=group,
        is_aggregatable=agg, is_sensitive=sensitive, is_default=default, lookup_config=lookup, format=fmt,
        default_width=width, default_align=align, synonyms=synonyms, description=desc,
    )


def j(alias, table, parent_alias, parent_column, child_column, join_type="LEFT", extra=None, desc=None):
    return dict(alias=alias, table_name=table, parent_alias=parent_alias, parent_column=parent_column,
                child_column=child_column, join_type=join_type, extra_condition=extra, description=desc)


DISTINCT = {"type": "distinct"}


def static(values):
    return {"type": "static", "values": values}


# Reusable field blocks -------------------------------------------------------
def contractor_fields(alias="c", default=True):
    return [
        f("contractor_code", "Contractor Code", alias, "code", cat="Contractor", group=True, default=default,
          lookup=DISTINCT, synonyms="contractor code,vendor code"),
        f("contractor_name", "Contractor Name", alias, "name", cat="Contractor", group=True, default=default,
          lookup=DISTINCT, width=220, synonyms="contractor,contractors,vendor,agency,contractor-wise"),
    ]


def unit_fields(alias="u", le_alias=None, default=True):
    out = [f("unit_name", "Unit", alias, "name", cat="Organisation", group=True, default=default, lookup=DISTINCT,
             synonyms="unit,units,plant,location,site,unit-wise,branch")]
    if le_alias:
        out.append(f("legal_entity_name", "Legal Entity", le_alias, "name", cat="Organisation", group=True,
                     lookup=DISTINCT, synonyms="legal entity,company,entity"))
    return out


def department_field(alias="d", default=False):
    return f("department_name", "Department", alias, "name", cat="Organisation", group=True, default=default,
             lookup=DISTINCT, synonyms="department,departments,dept,department-wise")


MODULES: list[dict] = [
    # ------------------------------------------------------------------ A
    dict(
        module_key="contractor", name="Contractor Management", base_table="contractor", base_alias="c",
        description="Contractor master with registration and current licence details.", icon="building",
        scope_unit_field="c.unit_id", scope_contractor_field="c.id",
        joins=[
            j("u", "unit", "c", "unit_id", "id"),
            j("le", "legal_entity", "u", "legal_entity_id", "id"),
            j("lic", "contractor_licence", "c", "id", "contractor_id", extra={"column": "is_current", "value": True},
              desc="Current licence only"),
        ],
        fields=[
            *contractor_fields("c"),
            f("pan", "PAN", "c", "pan", cat="Contractor", sensitive=True, synonyms="pan,pan number"),
            f("gstin", "GSTIN", "c", "gstin", cat="Contractor", synonyms="gst,gstin"),
            f("address", "Address", "c", "address", cat="Contact", sort=False, width=260),
            f("contact_person", "Contact Person", "c", "contact_person", cat="Contact"),
            f("mobile_number", "Mobile Number", "c", "mobile", cat="Contact", sensitive=True, synonyms="mobile,phone"),
            f("email", "Email", "c", "email", cat="Contact", sensitive=True),
            f("contractor_status", "Contractor Status", "c", "status", cat="Contractor", group=True, default=True,
              lookup=static(STATUS_ACTIVE), synonyms="status,active,inactive"),
            f("registration_date", "Registration Date", "c", "registration_date", "date", "Contractor",
              synonyms="registered"),
            *unit_fields("u", "le"),
            f("licence_number", "Licence Number", "lic", "licence_number", cat="Licence", synonyms="licence,license"),
            f("licence_issue_date", "Licence Issue Date", "lic", "issue_date", "date", "Licence"),
            f("licence_expiry_date", "Licence Expiry Date", "lic", "expiry_date", "date", "Licence", default=True,
              synonyms="licence expiry,license expiry,expire,expiring,expires"),
            f("licence_days_remaining", "Licence Days Remaining", "lic", "expiry_date", "integer", "Licence",
              expr="days_until", agg=True, synonyms="days remaining"),
            f("licence_status", "Licence Status", "lic", "expiry_date", cat="Licence", expr="licence_status", group=True,
              lookup=static(LIC_STATUS), synonyms="licence status,expired,expiring soon"),
        ],
    ),
    # ------------------------------------------------------------------ B
    dict(
        module_key="contractor_licence", name="Contractor Licence Management", base_table="contractor_licence",
        base_alias="lic", description="All contractor labour licences, renewals and expiry tracking.", icon="badge",
        scope_unit_field="c.unit_id", scope_contractor_field="lic.contractor_id",
        joins=[
            j("c", "contractor", "lic", "contractor_id", "id", "INNER"),
            j("u", "unit", "c", "unit_id", "id"),
        ],
        fields=[
            *contractor_fields("c"),
            *unit_fields("u", default=False),
            f("licence_number", "Licence Number", "lic", "licence_number", cat="Licence", default=True,
              synonyms="licence,license"),
            f("licence_type", "Licence Type", "lic", "licence_type", cat="Licence", group=True, lookup=DISTINCT),
            f("licence_issue_date", "Licence Issue Date", "lic", "issue_date", "date", "Licence", default=True),
            f("licence_expiry_date", "Licence Expiry Date", "lic", "expiry_date", "date", "Licence", default=True,
              synonyms="expiry,expire,expiring,expires,licence expiry"),
            f("days_remaining", "Days Remaining", "lic", "expiry_date", "integer", "Licence", expr="days_until",
              agg=True, default=True, synonyms="days remaining,days left"),
            f("renewal_status", "Renewal Application Status", "lic", "renewal_status", cat="Renewal", group=True,
              lookup=static(["Not Applied", "Applied", "Under Review", "Renewed", "Rejected"]), synonyms="renewal"),
            f("renewal_date", "Renewal Date", "lic", "renewal_date", "date", "Renewal"),
            f("licence_status", "Licence Status", "lic", "expiry_date", cat="Licence", expr="licence_status",
              group=True, default=True, lookup=static(LIC_STATUS), synonyms="status,expired,valid"),
            f("is_current", "Current Licence", "lic", "is_current", "boolean", "Licence"),
        ],
    ),
    # ------------------------------------------------------------------ C
    dict(
        module_key="employee", name="Employee Management", base_table="employee", base_alias="e",
        description="Contract workforce with organisation, contractor and work order details.", icon="users",
        scope_unit_field="e.unit_id", scope_contractor_field="e.contractor_id",
        joins=[
            j("c", "contractor", "e", "contractor_id", "id"),
            j("u", "unit", "e", "unit_id", "id"),
            j("le", "legal_entity", "u", "legal_entity_id", "id"),
            j("d", "department", "e", "department_id", "id"),
            j("dg", "designation", "e", "designation_id", "id"),
            j("wo", "work_order", "e", "work_order_id", "id"),
        ],
        fields=[
            f("employee_code", "Employee Code", "e", "emp_code", cat="Employee", default=True, agg=True,
              synonyms="employee code,emp code,employee id"),
            f("employee_name", "Employee Name", "e", "name", cat="Employee", default=True, width=200,
              synonyms="employee,employees,worker,workers,name"),
            f("gender", "Gender", "e", "gender", cat="Employee", group=True, lookup=static(["Male", "Female", "Other"])),
            f("date_of_birth", "Date of Birth", "e", "dob", "date", "Employee", sensitive=False, synonyms="dob,birth"),
            f("age", "Age (Years)", "e", "dob", "integer", "Employee", expr="years_since", agg=True),
            f("date_of_joining", "Date of Joining", "e", "doj", "date", "Employee", default=True,
              synonyms="joined,joining,doj,join"),
            f("service_days", "Service (Days)", "e", "doj", "integer", "Employee", expr="days_since", agg=True),
            department_field("d", default=True),
            f("designation_name", "Designation", "dg", "name", cat="Organisation", group=True, lookup=DISTINCT,
              synonyms="designation,designation-wise,role"),
            *contractor_fields("c"),
            *unit_fields("u", "le"),
            f("work_order_number", "Work Order", "wo", "wo_number", cat="Work Order", group=True, lookup=DISTINCT,
              synonyms="work order,wo"),
            f("employee_status", "Employee Status", "e", "status", cat="Employee", group=True, default=True,
              lookup=static(EMP_STATUS), synonyms="status,active,inactive"),
            f("employee_category", "Employee Category", "e", "category", cat="Employee", group=True,
              lookup=static(["Skilled", "Semi-Skilled", "Unskilled", "Highly Skilled"]), synonyms="category,skill"),
            f("uan", "UAN", "e", "uan", cat="Statutory", sensitive=True),
            f("employee_mobile", "Mobile Number", "e", "mobile", cat="Employee", sensitive=True, synonyms="mobile,phone"),
        ],
    ),
    # ------------------------------------------------------------------ D
    dict(
        module_key="work_order", name="Work Order Management", base_table="work_order", base_alias="wo",
        description="Work orders issued to contractors with value, manpower and validity.", icon="file",
        scope_unit_field="wo.unit_id", scope_contractor_field="wo.contractor_id",
        joins=[
            j("c", "contractor", "wo", "contractor_id", "id"),
            j("u", "unit", "wo", "unit_id", "id"),
            j("d", "department", "wo", "department_id", "id"),
        ],
        fields=[
            f("work_order_number", "Work Order Number", "wo", "wo_number", cat="Work Order", default=True,
              group=True, agg=True, synonyms="work order,wo"),
            f("work_order_date", "Work Order Date", "wo", "wo_date", "date", "Work Order"),
            *contractor_fields("c"),
            *unit_fields("u"),
            department_field("d"),
            f("start_date", "Start Date", "wo", "start_date", "date", "Validity", default=True),
            f("end_date", "End Date", "wo", "end_date", "date", "Validity", default=True,
              synonyms="end date,expiry,expire,expiring,expires"),
            f("days_to_expiry", "Days to Expiry", "wo", "end_date", "integer", "Validity", expr="days_until", agg=True,
              synonyms="days remaining"),
            f("approved_manpower", "Approved Manpower", "wo", "approved_manpower", "integer", "Work Order",
              agg=True, default=True, synonyms="manpower,headcount"),
            f("work_order_value", "Work Order Value", "wo", "wo_value", "decimal", "Work Order", agg=True,
              fmt="currency", synonyms="value,amount"),
            f("work_order_status", "Work Order Status", "wo", "status", cat="Work Order", group=True, default=True,
              lookup=static(["Active", "Completed", "Expired", "Cancelled", "On Hold"]), synonyms="status"),
        ],
    ),
    # ------------------------------------------------------------------ E
    dict(
        module_key="attendance", name="Attendance Management", base_table="attendance", base_alias="a",
        description="Daily punch, working hours and overtime records.", icon="clock",
        scope_unit_field="e.unit_id", scope_contractor_field="e.contractor_id",
        joins=[
            j("e", "employee", "a", "employee_id", "id", "INNER"),
            j("c", "contractor", "e", "contractor_id", "id"),
            j("u", "unit", "e", "unit_id", "id"),
            j("d", "department", "e", "department_id", "id"),
        ],
        fields=[
            f("employee_code", "Employee Code", "e", "emp_code", cat="Employee", default=True, agg=True, group=True,
              synonyms="employee code,emp code"),
            f("employee_name", "Employee Name", "e", "name", cat="Employee", default=True, group=True,
              synonyms="employee,employees,worker,workers"),
            f("contractor_code", "Contractor Code", "c", "code", cat="Contractor", group=True, lookup=DISTINCT),
            f("contractor_name", "Contractor", "c", "name", cat="Contractor", group=True, default=True,
              lookup=DISTINCT, synonyms="contractor,contractors,vendor,contractor-wise"),
            *unit_fields("u", default=True),
            department_field("d"),
            f("shift_date", "Shift Date", "a", "shift_date", "date", "Attendance", default=True, group=True,
              synonyms="date,day,daily,attendance date"),
            f("attendance_month", "Attendance Month", "a", "shift_date", cat="Attendance", expr="year_month",
              group=True, synonyms="month,monthly"),
            f("shift", "Shift", "a", "shift", cat="Attendance", group=True, default=True,
              lookup=static(["A", "B", "C", "G"])),
            f("punch_in", "Punch In", "a", "punch_in", "datetime", "Attendance", default=True),
            f("punch_out", "Punch Out", "a", "punch_out", "datetime", "Attendance", default=True),
            f("working_hours", "Working Hours", "a", "working_hours", "decimal", "Hours", agg=True, default=True,
              fmt="hours", synonyms="working hours,hours worked"),
            f("overtime_hours", "Overtime Hours", "a", "ot_hours", "decimal", "Hours", agg=True, default=True,
              fmt="hours", synonyms="overtime,ot,ot hours"),
            f("attendance_status", "Attendance Status", "a", "status", cat="Attendance", group=True, default=True,
              lookup=static(["Present", "Absent", "Half Day", "Leave", "Week Off"]),
              synonyms="status,present,absent"),
        ],
    ),
    # ------------------------------------------------------------------ F
    dict(
        module_key="payroll", name="Payroll Management", base_table="payroll", base_alias="p",
        description="Monthly wage register with earnings, deductions and payment status.", icon="wallet",
        scope_unit_field="e.unit_id", scope_contractor_field="e.contractor_id",
        joins=[
            j("e", "employee", "p", "employee_id", "id", "INNER"),
            j("c", "contractor", "e", "contractor_id", "id"),
            j("u", "unit", "e", "unit_id", "id"),
            j("d", "department", "e", "department_id", "id"),
        ],
        fields=[
            f("employee_code", "Employee Code", "e", "emp_code", cat="Employee", default=True, agg=True, group=True),
            f("employee_name", "Employee Name", "e", "name", cat="Employee", default=True, group=True,
              synonyms="employee,employees,worker"),
            f("contractor_name", "Contractor", "c", "name", cat="Contractor", group=True, default=True,
              lookup=DISTINCT, synonyms="contractor,contractors,vendor,contractor-wise"),
            *unit_fields("u", default=False),
            department_field("d"),
            f("payroll_month", "Payroll Month", "p", "payroll_month", cat="Payroll", group=True, default=True,
              lookup=DISTINCT, synonyms="month,wage month,salary month"),
            f("basic", "Basic", "p", "basic", "decimal", "Earnings", agg=True, default=True, fmt="currency"),
            f("vda", "VDA", "p", "vda", "decimal", "Earnings", agg=True, fmt="currency"),
            f("hra", "HRA", "p", "hra", "decimal", "Earnings", agg=True, fmt="currency"),
            f("gross_salary", "Gross Salary", "p", "gross", "decimal", "Earnings", agg=True, default=True,
              fmt="currency", synonyms="gross,gross wages,gross salary"),
            f("pf", "PF", "p", "pf", "decimal", "Deductions", agg=True, default=True, fmt="currency",
              synonyms="provident fund,epf"),
            f("esi", "ESI", "p", "esi", "decimal", "Deductions", agg=True, default=True, fmt="currency"),
            f("net_salary", "Net Salary", "p", "net", "decimal", "Earnings", agg=True, default=True, fmt="currency",
              synonyms="net,net pay,wages,wage,salary,net wages"),
            f("wage_payment_status", "Wage Payment Status", "p", "payment_status", cat="Payroll", group=True,
              default=True, lookup=static(["Paid", "Pending", "On Hold", "Failed"]),
              synonyms="payment status,paid,unpaid"),
        ],
    ),
    # ------------------------------------------------------------------ G
    dict(
        module_key="compliance", name="Statutory Compliance", base_table="compliance_record", base_alias="cr",
        description="Monthly statutory submissions (PF, ESI, wage register, etc.) by contractor.", icon="shield",
        scope_unit_field="cr.unit_id", scope_contractor_field="cr.contractor_id",
        joins=[
            j("c", "contractor", "cr", "contractor_id", "id"),
            j("u", "unit", "cr", "unit_id", "id"),
        ],
        fields=[
            f("contractor_name", "Contractor", "c", "name", cat="Contractor", group=True, default=True,
              lookup=DISTINCT, synonyms="contractor,contractors,vendor,contractor-wise"),
            f("contractor_code", "Contractor Code", "c", "code", cat="Contractor", group=True, lookup=DISTINCT),
            *unit_fields("u"),
            f("compliance_type", "Compliance Type", "cr", "compliance_type", cat="Compliance", group=True,
              default=True, lookup=DISTINCT, synonyms="type,return"),
            f("compliance_period", "Compliance Period", "cr", "period", cat="Compliance", group=True, default=True,
              lookup=DISTINCT, synonyms="period,month"),
            f("due_date", "Due Date", "cr", "due_date", "date", "Dates", default=True, synonyms="due"),
            f("submission_date", "Submission Date", "cr", "submission_date", "date", "Dates", default=True,
              synonyms="submitted"),
            f("days_overdue", "Days Overdue", "cr", "due_date", "integer", "Dates", expr="days_overdue", agg=True),
            f("verification_status", "Verification Status", "cr", "verification_status", cat="Compliance",
              group=True, lookup=static(["Verified", "Pending", "Rejected"])),
            f("compliance_status", "Compliance Status", "cr", "compliance_status", cat="Compliance", group=True,
              default=True, lookup=static(["Submitted", "Pending", "Overdue", "Not Applicable"]),
              synonyms="status,pending,overdue,submitted"),
            f("violation_status", "Violation Status", "cr", "violation_status", cat="Compliance", group=True,
              lookup=static(["None", "Violation", "Under Review"])),
        ],
    ),
    # ------------------------------------------------------------------ H
    dict(
        module_key="violation", name="Violation Management", base_table="violation", base_alias="v",
        description="Labour law and safety violations raised against contractors.", icon="alert",
        scope_unit_field="v.unit_id", scope_contractor_field="v.contractor_id",
        joins=[
            j("c", "contractor", "v", "contractor_id", "id"),
            j("u", "unit", "v", "unit_id", "id"),
        ],
        fields=[
            f("contractor_name", "Contractor", "c", "name", cat="Contractor", group=True, default=True,
              lookup=DISTINCT, synonyms="contractor,contractors,vendor,contractor-wise"),
            f("contractor_code", "Contractor Code", "c", "code", cat="Contractor", group=True, lookup=DISTINCT),
            *unit_fields("u"),
            f("violation_category", "Violation Category", "v", "category", cat="Violation", group=True,
              default=True, lookup=DISTINCT, synonyms="category,type"),
            f("violation_description", "Violation Description", "v", "description", cat="Violation", width=300,
              sort=False),
            f("severity", "Severity", "v", "severity", cat="Violation", group=True, default=True,
              lookup=static(["Low", "Medium", "High", "Critical"])),
            f("violation_points", "Violation Points", "v", "points", "integer", "Violation", agg=True, default=True,
              synonyms="points"),
            f("identified_date", "Identified Date", "v", "identified_date", "date", "Dates", default=True),
            f("due_date", "Due Date", "v", "due_date", "date", "Dates"),
            f("days_open", "Days Open", "v", "identified_date", "integer", "Dates", expr="days_since", agg=True),
            f("corrective_action", "Corrective Action", "v", "corrective_action", cat="Violation", width=260,
              sort=False),
            f("closure_status", "Closure Status", "v", "closure_status", cat="Violation", group=True, default=True,
              lookup=static(["Open", "In Progress", "Closed"]), synonyms="status,open,closed"),
        ],
    ),
    # ------------------------------------------------------------------ I
    dict(
        module_key="organization", name="Organization Management", base_table="unit", base_alias="u",
        description="Group > Legal Entity > Unit hierarchy.", icon="network",
        scope_unit_field="u.id", scope_contractor_field=None,
        joins=[
            j("le", "legal_entity", "u", "legal_entity_id", "id", "INNER"),
            j("g", "org_group", "le", "group_id", "id", "INNER"),
        ],
        fields=[
            f("group_name", "Group", "g", "name", cat="Organisation", group=True, default=True, lookup=DISTINCT,
              synonyms="group"),
            f("group_code", "Group Code", "g", "code", cat="Organisation"),
            f("legal_entity_name", "Legal Entity", "le", "name", cat="Organisation", group=True, default=True,
              lookup=DISTINCT, synonyms="legal entity,company"),
            f("legal_entity_code", "Legal Entity Code", "le", "code", cat="Organisation"),
            f("unit_code", "Unit Code", "u", "code", cat="Organisation", default=True, agg=True),
            f("unit_name", "Unit", "u", "name", cat="Organisation", default=True, group=True, lookup=DISTINCT,
              synonyms="unit,plant,location"),
            f("unit_city", "City", "u", "city", cat="Location", group=True, default=True, lookup=DISTINCT),
            f("unit_state", "State", "u", "state", cat="Location", group=True, lookup=DISTINCT),
        ],
    ),
    # Organisation masters
    dict(
        module_key="department", name="Department Master", base_table="department", base_alias="d",
        description="Department master list.", icon="layers", scope_unit_field=None, scope_contractor_field=None,
        joins=[],
        fields=[
            f("department_code", "Department Code", "d", "code", cat="Organisation", default=True),
            f("department_name", "Department", "d", "name", cat="Organisation", default=True, lookup=DISTINCT),
        ],
    ),
    dict(
        module_key="designation", name="Designation Master", base_table="designation", base_alias="dg",
        description="Designation master list.", icon="layers", scope_unit_field=None, scope_contractor_field=None,
        joins=[],
        fields=[
            f("designation_code", "Designation Code", "dg", "code", cat="Organisation", default=True),
            f("designation_name", "Designation", "dg", "name", cat="Organisation", default=True, lookup=DISTINCT),
            f("skill_level", "Skill Level", "dg", "skill_level", cat="Organisation", group=True, default=True,
              lookup=DISTINCT),
        ],
    ),
]

CATEGORIES = [
    ("CONTRACTOR", "Contractor Reports", "Contractor master, licence and performance reports"),
    ("WORKFORCE", "Workforce Reports", "Employee strength and deployment reports"),
    ("ATTENDANCE", "Attendance Reports", "Attendance, shift and overtime reports"),
    ("PAYROLL", "Payroll Reports", "Wage and statutory deduction reports"),
    ("COMPLIANCE", "Compliance Reports", "Statutory compliance and violation reports"),
    ("OPERATIONS", "Operations Reports", "Work order and organisation reports"),
]
