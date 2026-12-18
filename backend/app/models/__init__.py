from app.models.clms import (  # noqa: F401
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
    Unit,
    Violation,
    WorkOrder,
)
from app.models.report import (  # noqa: F401
    ReportAIHistory,
    ReportCategory,
    ReportColumnMapping,
    ReportExecutionLog,
    ReportExport,
    ReportFavorite,
    ReportFieldMaster,
    ReportFilterMapping,
    ReportGroupMapping,
    ReportJoinMaster,
    ReportMaster,
    ReportModuleMaster,
    ReportParameter,
    ReportSchedule,
    ReportSortMapping,
    ReportUserPermission,
)
from app.models.user import AppUser  # noqa: F401

# Physical tables the report engine may read. Anything not here is never queryable.
REPORTABLE_TABLES = {
    "org_group", "legal_entity", "unit", "department", "designation", "contractor",
    "contractor_licence", "work_order", "employee", "attendance", "payroll",
    "compliance_record", "violation",
}
