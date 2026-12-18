"""CLMS business (source) tables that reports are built from."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import AuditMixin, Base

# ---------------------------------------------------------------- Organisation


class OrgGroup(AuditMixin, Base):
    __tablename__ = "org_group"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))


class LegalEntity(AuditMixin, Base):
    __tablename__ = "legal_entity"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(150))
    group_id: Mapped[int] = mapped_column(ForeignKey("org_group.id"), index=True)


class Unit(AuditMixin, Base):
    __tablename__ = "unit"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    city: Mapped[str | None] = mapped_column(String(80))
    state: Mapped[str | None] = mapped_column(String(80))
    legal_entity_id: Mapped[int] = mapped_column(ForeignKey("legal_entity.id"), index=True)


class Department(AuditMixin, Base):
    __tablename__ = "department"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))


class Designation(AuditMixin, Base):
    __tablename__ = "designation"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    skill_level: Mapped[str | None] = mapped_column(String(30))


# ---------------------------------------------------------------- Contractor


class Contractor(AuditMixin, Base):
    __tablename__ = "contractor"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(150), index=True)
    pan: Mapped[str | None] = mapped_column(String(10))
    gstin: Mapped[str | None] = mapped_column(String(15))
    address: Mapped[str | None] = mapped_column(Text)
    contact_person: Mapped[str | None] = mapped_column(String(120))
    mobile: Mapped[str | None] = mapped_column(String(15))
    email: Mapped[str | None] = mapped_column(String(150))
    status: Mapped[str] = mapped_column(String(20), default="Active", index=True)
    registration_date: Mapped[date | None] = mapped_column(Date)
    unit_id: Mapped[int] = mapped_column(ForeignKey("unit.id"), index=True)  # primary/home unit


class ContractorLicence(AuditMixin, Base):
    __tablename__ = "contractor_licence"
    id: Mapped[int] = mapped_column(primary_key=True)
    contractor_id: Mapped[int] = mapped_column(ForeignKey("contractor.id"), index=True)
    licence_number: Mapped[str] = mapped_column(String(40), index=True)
    licence_type: Mapped[str] = mapped_column(String(60))
    issue_date: Mapped[date] = mapped_column(Date)
    expiry_date: Mapped[date] = mapped_column(Date, index=True)
    renewal_status: Mapped[str] = mapped_column(String(30), default="Not Applied")
    renewal_date: Mapped[date | None] = mapped_column(Date)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)


# ---------------------------------------------------------------- Work orders / Employees


class WorkOrder(AuditMixin, Base):
    __tablename__ = "work_order"
    id: Mapped[int] = mapped_column(primary_key=True)
    wo_number: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    wo_date: Mapped[date] = mapped_column(Date)
    contractor_id: Mapped[int] = mapped_column(ForeignKey("contractor.id"), index=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("unit.id"), index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("department.id"), index=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date, index=True)
    approved_manpower: Mapped[int] = mapped_column(Integer)
    wo_value: Mapped[float] = mapped_column(Numeric(14, 2))
    status: Mapped[str] = mapped_column(String(20), default="Active", index=True)


class Employee(AuditMixin, Base):
    __tablename__ = "employee"
    id: Mapped[int] = mapped_column(primary_key=True)
    # Not unique on purpose: legacy imports can create duplicates (detected by anomaly checks)
    emp_code: Mapped[str] = mapped_column(String(20), index=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    gender: Mapped[str | None] = mapped_column(String(10))
    dob: Mapped[date | None] = mapped_column(Date)
    doj: Mapped[date | None] = mapped_column(Date, index=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("department.id"), index=True)
    designation_id: Mapped[int | None] = mapped_column(ForeignKey("designation.id"), index=True)
    contractor_id: Mapped[int] = mapped_column(ForeignKey("contractor.id"), index=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("unit.id"), index=True)
    work_order_id: Mapped[int | None] = mapped_column(ForeignKey("work_order.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="Active", index=True)
    category: Mapped[str | None] = mapped_column(String(30))
    uan: Mapped[str | None] = mapped_column(String(12))
    mobile: Mapped[str | None] = mapped_column(String(15))


class Attendance(AuditMixin, Base):
    __tablename__ = "attendance"
    __table_args__ = (Index("ix_attendance_emp_date", "employee_id", "shift_date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employee.id"), index=True)
    shift_date: Mapped[date] = mapped_column(Date, index=True)
    shift: Mapped[str] = mapped_column(String(10))
    punch_in: Mapped[datetime | None] = mapped_column(DateTime)
    punch_out: Mapped[datetime | None] = mapped_column(DateTime)
    working_hours: Mapped[float] = mapped_column(Float, default=0)
    ot_hours: Mapped[float] = mapped_column(Float, default=0)
    status: Mapped[str] = mapped_column(String(20), index=True)  # Present / Absent / Half Day / Leave / Week Off


class Payroll(AuditMixin, Base):
    __tablename__ = "payroll"
    __table_args__ = (Index("ix_payroll_emp_month", "employee_id", "payroll_month"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employee.id"), index=True)
    payroll_month: Mapped[str] = mapped_column(String(7), index=True)  # YYYY-MM
    basic: Mapped[float] = mapped_column(Numeric(12, 2))
    vda: Mapped[float] = mapped_column(Numeric(12, 2))
    hra: Mapped[float] = mapped_column(Numeric(12, 2))
    gross: Mapped[float] = mapped_column(Numeric(12, 2))
    pf: Mapped[float] = mapped_column(Numeric(12, 2))
    esi: Mapped[float] = mapped_column(Numeric(12, 2))
    net: Mapped[float] = mapped_column(Numeric(12, 2))
    payment_status: Mapped[str] = mapped_column(String(20), index=True)


# ---------------------------------------------------------------- Compliance / Violations


class ComplianceRecord(AuditMixin, Base):
    __tablename__ = "compliance_record"
    id: Mapped[int] = mapped_column(primary_key=True)
    contractor_id: Mapped[int] = mapped_column(ForeignKey("contractor.id"), index=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("unit.id"), index=True)
    compliance_type: Mapped[str] = mapped_column(String(60), index=True)
    period: Mapped[str] = mapped_column(String(7))  # YYYY-MM
    due_date: Mapped[date] = mapped_column(Date, index=True)
    submission_date: Mapped[date | None] = mapped_column(Date)
    verification_status: Mapped[str] = mapped_column(String(20))
    compliance_status: Mapped[str] = mapped_column(String(20), index=True)
    violation_status: Mapped[str] = mapped_column(String(20))


class Violation(AuditMixin, Base):
    __tablename__ = "violation"
    id: Mapped[int] = mapped_column(primary_key=True)
    contractor_id: Mapped[int] = mapped_column(ForeignKey("contractor.id"), index=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("unit.id"), index=True)
    category: Mapped[str] = mapped_column(String(60), index=True)
    description: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(20), index=True)
    points: Mapped[int] = mapped_column(Integer, default=0)
    identified_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    corrective_action: Mapped[str | None] = mapped_column(Text)
    closure_status: Mapped[str] = mapped_column(String(20), index=True)
