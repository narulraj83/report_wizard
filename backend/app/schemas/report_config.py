"""Canonical report configuration.

This JSON document is the ONLY thing the frontend, saved reports and the AI layer can send to
the query engine. It references logical field keys from the metadata registry - never SQL.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator

Operator = Literal[
    "eq", "neq", "contains", "not_contains", "starts_with", "ends_with",
    "gt", "lt", "gte", "lte", "between", "in", "not_in", "is_empty", "is_not_empty",
]
AggFunction = Literal["COUNT", "COUNT_DISTINCT", "SUM", "AVG", "MIN", "MAX"]
ReportType = Literal["TABULAR", "GROUPED", "SUMMARY", "CHART"]

OPERATOR_LABELS: dict[str, str] = {
    "eq": "Equals", "neq": "Not Equals", "contains": "Contains", "not_contains": "Does Not Contain",
    "starts_with": "Starts With", "ends_with": "Ends With", "gt": "Greater Than", "lt": "Less Than",
    "gte": "Greater Than or Equal", "lte": "Less Than or Equal", "between": "Between", "in": "IN",
    "not_in": "NOT IN", "is_empty": "Is Empty", "is_not_empty": "Is Not Empty",
}
AGG_LABELS: dict[str, str] = {
    "COUNT": "Count", "COUNT_DISTINCT": "Distinct Count", "SUM": "Sum", "AVG": "Average", "MIN": "Min", "MAX": "Max",
}

_KEY_PATTERN = r"^[a-z][a-z0-9_]{0,59}$|^\*$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ColumnConfig(_Strict):
    field: str = Field(pattern=_KEY_PATTERN)
    label: str | None = Field(default=None, max_length=120)
    width: int | None = Field(default=None, ge=40, le=800)
    align: Literal["left", "center", "right"] | None = None
    visible: bool = True
    default_value: str | None = Field(default=None, max_length=200)


class FilterCondition(_Strict):
    type: Literal["condition"] = "condition"
    field: str = Field(pattern=_KEY_PATTERN)
    operator: Operator
    value: Any = None
    value2: Any = None  # upper bound for BETWEEN


class FilterGroup(_Strict):
    type: Literal["group"] = "group"
    logic: Literal["AND", "OR"] = "AND"
    conditions: list[Annotated[Union[FilterCondition, "FilterGroup"], Field(discriminator="type")]] = Field(default_factory=list)


FilterGroup.model_rebuild()


class SortConfig(_Strict):
    field: str = Field(pattern=r"^[a-z*][a-z0-9_*]{0,80}$")  # field key or aggregate key
    direction: Literal["asc", "desc"] = "asc"


class AggregationConfig(_Strict):
    field: str = Field(pattern=_KEY_PATTERN)  # "*" allowed for COUNT
    function: AggFunction
    label: str | None = Field(default=None, max_length=120)

    @property
    def key(self) -> str:
        return f"{self.function.lower()}__{'all' if self.field == '*' else self.field}"


class HavingCondition(_Strict):
    aggregate: str = Field(pattern=r"^[a-z_]+__[a-z0-9_]+$")  # e.g. count__all
    operator: Literal["eq", "neq", "gt", "lt", "gte", "lte", "between"]
    value: float
    value2: float | None = None


class ChartConfig(_Strict):
    type: Literal["none", "bar", "line", "pie", "kpi"] = "none"
    x_field: str | None = None
    y_fields: list[str] = Field(default_factory=list)


class ReportOptions(_Strict):
    show_subtotals: bool = True
    show_grand_total: bool = True


class ReportConfig(_Strict):
    module: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    report_type: ReportType = "TABULAR"
    columns: list[ColumnConfig] = Field(default_factory=list)
    filters: FilterGroup = Field(default_factory=FilterGroup)
    group_by: list[str] = Field(default_factory=list, max_length=5)
    sort: list[SortConfig] = Field(default_factory=list, max_length=10)
    aggregations: list[AggregationConfig] = Field(default_factory=list, max_length=20)
    having: list[HavingCondition] = Field(default_factory=list, max_length=10)
    options: ReportOptions = Field(default_factory=ReportOptions)
    chart: ChartConfig = Field(default_factory=ChartConfig)

    @field_validator("columns")
    @classmethod
    def _max_cols(cls, v):
        if len(v) > 80:
            raise ValueError("A report can contain at most 80 columns")
        return v

    @property
    def is_summary(self) -> bool:
        return self.report_type == "SUMMARY" or (self.report_type == "CHART" and bool(self.group_by) and bool(self.aggregations))


class RunRequest(_Strict):
    config: ReportConfig
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=50, ge=1, le=1000)
    search: str | None = Field(default=None, max_length=100)
    sort_override: list[SortConfig] | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)


class ExecuteRequest(_Strict):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=50, ge=1, le=1000)
    search: str | None = Field(default=None, max_length=100)
    sort_override: list[SortConfig] | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)


class ValidationIssue(BaseModel):
    path: str
    message: str


class ValidationResult(BaseModel):
    valid: bool
    errors: list[ValidationIssue] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ResultColumn(BaseModel):
    key: str
    label: str
    data_type: str
    kind: Literal["field", "aggregate"] = "field"
    format: str | None = None
    align: str | None = None
    width: int | None = None


class DisplayRow(BaseModel):
    kind: Literal["header", "data", "subtotal"]
    level: int = 0
    field: str | None = None
    value: Any = None
    continued: bool = False
    row: dict[str, Any] | None = None
    group: dict[str, Any] | None = None
    values: dict[str, Any] | None = None
    count: int | None = None


class ReportResult(BaseModel):
    columns: list[ResultColumn]
    rows: list[dict[str, Any]]
    display_rows: list[DisplayRow] | None = None
    total_rows: int
    page: int
    page_size: int
    total_pages: int
    summary_mode: bool
    grand_total: dict[str, Any] | None = None
    applied_filters: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    execution_ms: int = 0
