"""Report engine tables: metadata registry, saved reports, schedules, logs and AI history."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import AuditMixin, Base


# 1
class ReportCategory(AuditMixin, Base):
    __tablename__ = "report_category"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    display_order: Mapped[int] = mapped_column(Integer, default=0)


# 3
class ReportModuleMaster(AuditMixin, Base):
    __tablename__ = "report_module_master"
    id: Mapped[int] = mapped_column(primary_key=True)
    module_key: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    base_table: Mapped[str] = mapped_column(String(60))
    base_alias: Mapped[str] = mapped_column(String(30))
    # Field keys (within the module) used to apply the user's data scope
    scope_unit_field: Mapped[str | None] = mapped_column(String(60))
    scope_contractor_field: Mapped[str | None] = mapped_column(String(60))
    icon: Mapped[str | None] = mapped_column(String(40))
    display_order: Mapped[int] = mapped_column(Integer, default=0)

    fields: Mapped[list[ReportFieldMaster]] = relationship(back_populates="module", order_by="ReportFieldMaster.display_order")
    joins: Mapped[list[ReportJoinMaster]] = relationship(back_populates="module")


# 4
class ReportFieldMaster(AuditMixin, Base):
    __tablename__ = "report_field_master"
    __table_args__ = (UniqueConstraint("module_id", "field_key", name="uq_field_module_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    module_id: Mapped[int] = mapped_column(ForeignKey("report_module_master.id"), index=True)
    field_key: Mapped[str] = mapped_column(String(60))  # logical identifier, e.g. contractor_name
    display_name: Mapped[str] = mapped_column(String(120))
    field_category: Mapped[str | None] = mapped_column(String(60))  # UI grouping
    table_alias: Mapped[str | None] = mapped_column(String(30))
    column_name: Mapped[str | None] = mapped_column(String(60))
    expression_key: Mapped[str | None] = mapped_column(String(60))  # approved computed expression
    data_type: Mapped[str] = mapped_column(String(20))  # string|integer|decimal|date|datetime|boolean
    is_filterable: Mapped[bool] = mapped_column(Boolean, default=True)
    is_sortable: Mapped[bool] = mapped_column(Boolean, default=True)
    is_groupable: Mapped[bool] = mapped_column(Boolean, default=False)
    is_aggregatable: Mapped[bool] = mapped_column(Boolean, default=False)
    is_sensitive: Mapped[bool] = mapped_column(Boolean, default=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    lookup_config: Mapped[dict | None] = mapped_column(JSON)  # {"type":"static","values":[...]} | {"type":"distinct"}
    format: Mapped[str | None] = mapped_column(String(30))  # currency|number|date|hours
    default_width: Mapped[int | None] = mapped_column(Integer)
    default_align: Mapped[str | None] = mapped_column(String(10))
    description: Mapped[str | None] = mapped_column(Text)
    synonyms: Mapped[str | None] = mapped_column(Text)  # comma separated, used by AI parser
    display_order: Mapped[int] = mapped_column(Integer, default=0)

    module: Mapped[ReportModuleMaster] = relationship(back_populates="fields")


# 5
class ReportJoinMaster(AuditMixin, Base):
    """Approved joins. alias JOIN table ON alias.child_column = parent_alias.parent_column"""

    __tablename__ = "report_join_master"
    __table_args__ = (UniqueConstraint("module_id", "alias", name="uq_join_module_alias"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    module_id: Mapped[int] = mapped_column(ForeignKey("report_module_master.id"), index=True)
    alias: Mapped[str] = mapped_column(String(30))
    table_name: Mapped[str] = mapped_column(String(60))
    parent_alias: Mapped[str] = mapped_column(String(30))
    parent_column: Mapped[str] = mapped_column(String(60))
    child_column: Mapped[str] = mapped_column(String(60))
    join_type: Mapped[str] = mapped_column(String(10), default="LEFT")
    extra_condition: Mapped[dict | None] = mapped_column(JSON)  # {"column": "is_current", "value": true}
    description: Mapped[str | None] = mapped_column(String(200))

    module: Mapped[ReportModuleMaster] = relationship(back_populates="joins")


# 2
class ReportMaster(AuditMixin, Base):
    __tablename__ = "report_master"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("report_category.id"), index=True)
    module_id: Mapped[int] = mapped_column(ForeignKey("report_module_master.id"), index=True)
    report_type: Mapped[str] = mapped_column(String(20), default="TABULAR")  # TABULAR|SUMMARY|GROUPED|CHART
    visibility: Mapped[str] = mapped_column(String(20), default="PRIVATE", index=True)  # PRIVATE|SHARED|PUBLIC
    owner_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"), index=True)
    config_json: Mapped[dict] = mapped_column(JSON)  # canonical ReportConfig
    is_template: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    is_draft: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    execution_count: Mapped[int] = mapped_column(Integer, default=0)
    last_executed_at: Mapped[datetime | None] = mapped_column(DateTime)

    module: Mapped[ReportModuleMaster] = relationship()
    category: Mapped[ReportCategory | None] = relationship()
    columns: Mapped[list[ReportColumnMapping]] = relationship(cascade="all, delete-orphan", order_by="ReportColumnMapping.display_order")
    filters: Mapped[list[ReportFilterMapping]] = relationship(cascade="all, delete-orphan")
    groups: Mapped[list[ReportGroupMapping]] = relationship(cascade="all, delete-orphan")
    sorts: Mapped[list[ReportSortMapping]] = relationship(cascade="all, delete-orphan")
    parameters: Mapped[list[ReportParameter]] = relationship(cascade="all, delete-orphan")


# 6
class ReportColumnMapping(AuditMixin, Base):
    __tablename__ = "report_column_mapping"
    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("report_master.id", ondelete="CASCADE"), index=True)
    field_id: Mapped[int] = mapped_column(ForeignKey("report_field_master.id"), index=True)
    display_label: Mapped[str | None] = mapped_column(String(120))
    display_order: Mapped[int] = mapped_column(Integer, default=0)
    width: Mapped[int | None] = mapped_column(Integer)
    alignment: Mapped[str | None] = mapped_column(String(10))
    is_visible: Mapped[bool] = mapped_column(Boolean, default=True)
    default_value: Mapped[str | None] = mapped_column(String(200))


# 7
class ReportFilterMapping(AuditMixin, Base):
    """Flattened filter tree (config_json remains the source of truth)."""

    __tablename__ = "report_filter_mapping"
    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("report_master.id", ondelete="CASCADE"), index=True)
    group_path: Mapped[str] = mapped_column(String(60))  # e.g. "0", "0.1"
    logic: Mapped[str] = mapped_column(String(5))  # logic of the containing group
    field_id: Mapped[int | None] = mapped_column(ForeignKey("report_field_master.id"))
    operator: Mapped[str | None] = mapped_column(String(20))
    value_json: Mapped[dict | list | str | None] = mapped_column(JSON)
    sequence: Mapped[int] = mapped_column(Integer, default=0)


# 8
class ReportGroupMapping(AuditMixin, Base):
    __tablename__ = "report_group_mapping"
    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("report_master.id", ondelete="CASCADE"), index=True)
    field_id: Mapped[int] = mapped_column(ForeignKey("report_field_master.id"))
    level: Mapped[int] = mapped_column(Integer, default=1)
    show_subtotal: Mapped[bool] = mapped_column(Boolean, default=True)


# 9
class ReportSortMapping(AuditMixin, Base):
    __tablename__ = "report_sort_mapping"
    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("report_master.id", ondelete="CASCADE"), index=True)
    field_id: Mapped[int] = mapped_column(ForeignKey("report_field_master.id"))
    direction: Mapped[str] = mapped_column(String(4), default="ASC")
    sequence: Mapped[int] = mapped_column(Integer, default=0)


# 10
class ReportParameter(AuditMixin, Base):
    __tablename__ = "report_parameter"
    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("report_master.id", ondelete="CASCADE"), index=True)
    param_key: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(120))
    data_type: Mapped[str] = mapped_column(String(20), default="string")
    default_value: Mapped[str | None] = mapped_column(String(200))
    is_required: Mapped[bool] = mapped_column(Boolean, default=False)


# 11
class ReportSchedule(AuditMixin, Base):
    __tablename__ = "report_schedule"
    __table_args__ = (Index("ix_schedule_due", "is_active", "next_run_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("report_master.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"), index=True)
    name: Mapped[str] = mapped_column(String(150))
    frequency: Mapped[str] = mapped_column(String(10))  # DAILY|WEEKLY|MONTHLY|CUSTOM
    time_of_day: Mapped[str] = mapped_column(String(5), default="08:00")
    day_of_week: Mapped[int | None] = mapped_column(Integer)  # 0=Mon
    day_of_month: Mapped[int | None] = mapped_column(Integer)
    cron_expression: Mapped[str | None] = mapped_column(String(100))
    export_format: Mapped[str] = mapped_column(String(10), default="xlsx")
    recipients: Mapped[list] = mapped_column(JSON, default=list)
    parameters: Mapped[dict | None] = mapped_column(JSON)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_status: Mapped[str | None] = mapped_column(String(20))
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, default=2)
    lock_token: Mapped[str | None] = mapped_column(String(64))
    locked_at: Mapped[datetime | None] = mapped_column(DateTime)

    report: Mapped[ReportMaster] = relationship()


# 12
class ReportExecutionLog(AuditMixin, Base):
    __tablename__ = "report_execution_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int | None] = mapped_column(ForeignKey("report_master.id", ondelete="SET NULL"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"), index=True)
    schedule_id: Mapped[int | None] = mapped_column(ForeignKey("report_schedule.id", ondelete="SET NULL"), index=True)
    execution_type: Mapped[str] = mapped_column(String(20), index=True)  # PREVIEW|EXECUTE|EXPORT|SCHEDULED
    status: Mapped[str] = mapped_column(String(20), index=True)  # SUCCESS|FAILED|RUNNING
    module_key: Mapped[str | None] = mapped_column(String(40))
    report_name: Mapped[str | None] = mapped_column(String(150))
    row_count: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    export_format: Mapped[str | None] = mapped_column(String(10))
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    attempt: Mapped[int] = mapped_column(Integer, default=1)


# 13
class ReportUserPermission(AuditMixin, Base):
    __tablename__ = "report_user_permission"
    __table_args__ = (UniqueConstraint("report_id", "user_id", name="uq_report_user_perm"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("report_master.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"), index=True)
    can_view: Mapped[bool] = mapped_column(Boolean, default=True)
    can_edit: Mapped[bool] = mapped_column(Boolean, default=False)
    can_execute: Mapped[bool] = mapped_column(Boolean, default=True)
    can_export: Mapped[bool] = mapped_column(Boolean, default=False)
    can_schedule: Mapped[bool] = mapped_column(Boolean, default=False)


# 14
class ReportFavorite(AuditMixin, Base):
    __tablename__ = "report_favorites"
    __table_args__ = (UniqueConstraint("report_id", "user_id", name="uq_report_fav"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("report_master.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"), index=True)


# 15
class ReportAIHistory(AuditMixin, Base):
    __tablename__ = "report_ai_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"), index=True)
    report_id: Mapped[int | None] = mapped_column(ForeignKey("report_master.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(30), index=True)  # GENERATE|MODIFY|SUMMARIZE|ANOMALY|SUGGEST|CHAT
    prompt: Mapped[str | None] = mapped_column(Text)
    response_json: Mapped[dict | list | None] = mapped_column(JSON)
    provider: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="SUCCESS")
    error_message: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int | None] = mapped_column(Integer)


# Supporting table: generated export files
class ReportExport(AuditMixin, Base):
    __tablename__ = "report_export"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # uuid
    report_id: Mapped[int | None] = mapped_column(ForeignKey("report_master.id", ondelete="SET NULL"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"), index=True)
    export_format: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), default="PENDING")  # PENDING|RUNNING|COMPLETED|FAILED
    file_name: Mapped[str | None] = mapped_column(String(255))
    file_path: Mapped[str | None] = mapped_column(String(500))
    row_count: Mapped[int | None] = mapped_column(Integer)
    error_message: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
