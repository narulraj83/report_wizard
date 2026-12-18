"""Secure, metadata-driven query builder.

* Every field reference is resolved through the metadata registry (unknown keys are rejected).
* Joins are only those approved in report_join_master for the module and are added on demand.
* Only tables listed in REPORTABLE_TABLES can ever appear in a FROM clause.
* All values are bound parameters; there is no code path that accepts SQL text from callers.
* The user's hierarchy scope (unit / contractor) is always AND-ed into the WHERE clause.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable

from sqlalchemy import Integer, Select, String, and_, case, cast, distinct, func, literal, or_, select
from sqlalchemy.sql.elements import ColumnElement

from app.core.database import Base
from app.core.security import CurrentUser, Perm
from app.models import REPORTABLE_TABLES
from app.schemas.report_config import (
    AGG_LABELS,
    AggregationConfig,
    FilterGroup,
    ReportConfig,
    SortConfig,
    ValidationIssue,
)
from app.services import filter_service as fs
from app.services.metadata_service import FieldMeta, ModuleMeta


class ReportValidationError(Exception):
    def __init__(self, errors: list[ValidationIssue]):
        self.errors = errors
        super().__init__("; ".join(f"{e.path}: {e.message}" for e in errors))


# --------------------------------------------------------------------------- computed expressions
def _jd(x):
    return func.julianday(x)


def _today(today: date):
    return literal(today.isoformat())


ComputedFn = Callable[[Any, str, date], ColumnElement]

COMPUTED_EXPRESSIONS: dict[str, tuple[ComputedFn, str]] = {
    # key: (builder(table_alias, column, today) -> expression, result data type)
    "days_until": (lambda t, col, today: cast(_jd(t.c[col]) - _jd(_today(today)), Integer), "integer"),
    "days_since": (lambda t, col, today: cast(_jd(_today(today)) - _jd(t.c[col]), Integer), "integer"),
    "years_since": (lambda t, col, today: cast((_jd(_today(today)) - _jd(t.c[col])) / 365.25, Integer), "integer"),
    "year_month": (lambda t, col, today: func.strftime("%Y-%m", t.c[col]), "string"),
    "licence_status": (
        lambda t, col, today: case(
            (t.c[col].is_(None), literal("No Licence")),
            (t.c[col] < today, literal("Expired")),
            (t.c[col] <= today + timedelta(days=30), literal("Expiring Soon")),
            else_=literal("Valid"),
        ),
        "string",
    ),
    "days_overdue": (
        lambda t, col, today: cast(
            func.max(
                case(
                    (t.c.submission_date.is_(None), _jd(_today(today)) - _jd(t.c[col])),
                    else_=_jd(t.c.submission_date) - _jd(t.c[col]),
                ),
                0,
            ),
            Integer,
        ),
        "integer",
    ),
}


def agg_key(function: str, field_key: str) -> str:
    return f"{function.lower()}__{'all' if field_key == '*' else field_key}"


# --------------------------------------------------------------------------- validation
def validate_config(config: ReportConfig, module: ModuleMeta | None, user: CurrentUser | None,
                    today: date | None = None, params: dict | None = None) -> tuple[list[ValidationIssue], list[str]]:
    errors: list[ValidationIssue] = []
    warnings: list[str] = []
    today = today or date.today()

    def err(path, msg):
        errors.append(ValidationIssue(path=path, message=msg))

    if module is None:
        err("module", f"Unknown report module '{config.module}'")
        return errors, warnings

    can_sensitive = user is None or user.has(Perm.SENSITIVE_VIEW)

    def resolve(key: str, path: str) -> FieldMeta | None:
        f = module.fields.get(key)
        if f is None:
            err(path, f"Unknown field '{key}' for module '{module.name}'")
            return None
        if f.sensitive and not can_sensitive:
            err(path, f"You are not authorised to use the restricted field '{f.display_name}'")
            return None
        return f

    seen = set()
    for i, c in enumerate(config.columns):
        f = resolve(c.field, f"columns[{i}]")
        if f and c.field in seen:
            warnings.append(f"Column '{f.display_name}' is selected more than once; duplicates are ignored")
        seen.add(c.field)

    summary = config.is_summary
    if not summary and not any(c.visible for c in config.columns):
        err("columns", "Select at least one visible column")

    count, depth = fs.count_conditions(config.filters)
    if depth > fs.MAX_FILTER_DEPTH:
        err("filters", f"Filter groups can be nested at most {fs.MAX_FILTER_DEPTH} levels deep")
    if count > fs.MAX_FILTER_CONDITIONS:
        err("filters", f"At most {fs.MAX_FILTER_CONDITIONS} filter conditions are allowed")
    for path, _logic, item in fs.iter_conditions(config.filters):
        if isinstance(item, FilterGroup):
            if not item.conditions:
                warnings.append("An empty filter group was ignored")
            continue
        p = f"filters{path[1:]}"
        f = resolve(item.field, p)
        if not f:
            continue
        if not f.filterable:
            err(p, f"Field '{f.display_name}' cannot be filtered")
            continue
        if item.operator not in f.operators:
            err(p, f"Operator '{item.operator}' is not supported for {f.data_type} field '{f.display_name}'")
            continue
        try:
            fs.check_condition(item, f.data_type, today, params)
        except fs.FilterValueError as e:
            err(p, f"{f.display_name}: {e}")

    for i, g in enumerate(config.group_by):
        f = resolve(g, f"group_by[{i}]")
        if f and not f.groupable:
            err(f"group_by[{i}]", f"Field '{f.display_name}' cannot be used for grouping")
    if len(set(config.group_by)) != len(config.group_by):
        err("group_by", "A field can only be used once for grouping")

    agg_keys: set[str] = set()
    for i, a in enumerate(config.aggregations):
        p = f"aggregations[{i}]"
        if a.field == "*":
            if a.function != "COUNT":
                err(p, "Only COUNT can be applied to all records")
        else:
            f = resolve(a.field, p)
            if f and a.function not in f.aggregations:
                err(p, f"{AGG_LABELS[a.function]} is not allowed on '{f.display_name}'")
        k = agg_key(a.function, a.field)
        if k in agg_keys:
            warnings.append(f"Aggregation '{k}' is defined more than once")
        agg_keys.add(k)

    if summary and not config.group_by and not config.aggregations:
        err("report_type", "A summary report needs at least one group-by field or aggregation")

    for i, h in enumerate(config.having):
        if not summary:
            err(f"having[{i}]", "Aggregate conditions are only supported for summary reports")
        elif h.aggregate not in agg_keys:
            err(f"having[{i}]", f"Aggregate '{h.aggregate}' is not defined in aggregations")
        if h.operator == "between" and h.value2 is None:
            err(f"having[{i}]", "BETWEEN requires two values")

    for i, s in enumerate(config.sort):
        p = f"sort[{i}]"
        if s.field in agg_keys:
            if not summary:
                err(p, "Sorting by an aggregate requires a summary report")
            continue
        f = resolve(s.field, p)
        if f and not f.sortable:
            err(p, f"Field '{f.display_name}' cannot be sorted")
        elif f and summary and s.field not in config.group_by:
            err(p, f"In a summary report you can only sort by grouped fields or aggregates ('{f.display_name}')")

    if config.chart.type != "none":
        result_keys = set(agg_keys) | set(config.group_by) | {c.field for c in config.columns} | {"_rows"}
        if config.chart.x_field and config.chart.x_field not in result_keys:
            err("chart.x_field", "Chart X axis must be one of the report's columns")
        for y in config.chart.y_fields:
            if y not in result_keys:
                err("chart.y_fields", f"Chart value '{y}' must be one of the report's columns")

    return errors, warnings


# --------------------------------------------------------------------------- builder
@dataclass
class BuiltQuery:
    stmt: Select
    count_stmt: Select
    group_keys: list[str]
    agg_keys: list[str]
    where: ColumnElement | None
    labels: dict[str, str] = field(default_factory=dict)


class QueryBuilder:
    def __init__(self, module: ModuleMeta, user: CurrentUser | None, today: date | None = None,
                 params: dict | None = None):
        self.module = module
        self.user = user
        self.today = today or date.today()
        self.params = params or {}
        self._aliases: dict[str, Any] = {}
        self._order: list[str] = []

    # ---- alias / join resolution
    def _table_for(self, alias: str):
        if alias in self._aliases:
            return self._aliases[alias]
        if alias == self.module.base_alias:
            tname = self.module.base_table
        else:
            j = self.module.joins.get(alias)
            if j is None:
                raise ReportValidationError([ValidationIssue(path="metadata", message=f"Unapproved relationship '{alias}'")])
            tname = j.table
        if tname not in REPORTABLE_TABLES or tname not in Base.metadata.tables:
            raise ReportValidationError([ValidationIssue(path="metadata", message="Access to this entity is not permitted")])
        t = Base.metadata.tables[tname].alias(alias)
        self._aliases[alias] = t
        return t

    def _require(self, alias: str, _depth: int = 0) -> None:
        if _depth > 10:
            raise ReportValidationError([ValidationIssue(path="metadata", message="Join path too deep or cyclic")])
        if alias == self.module.base_alias or alias in self._order:
            self._table_for(alias)
            return
        j = self.module.joins.get(alias)
        if j is None:
            raise ReportValidationError([ValidationIssue(path="metadata", message=f"Unapproved relationship '{alias}'")])
        self._require(j.parent_alias, _depth + 1)
        self._table_for(alias)
        if alias not in self._order:
            self._order.append(alias)

    def _physical(self, spec: str) -> ColumnElement:
        alias, column = spec.split(".", 1)
        self._require(alias)
        return self._table_for(alias).c[column]

    def field(self, key: str) -> FieldMeta:
        f = self.module.fields.get(key)
        if f is None:
            raise ReportValidationError([ValidationIssue(path=key, message=f"Unknown field '{key}'")])
        if f.sensitive and self.user is not None and not self.user.has(Perm.SENSITIVE_VIEW):
            raise ReportValidationError([ValidationIssue(path=key, message="Restricted field")])
        return f

    def expr(self, key: str) -> ColumnElement:
        f = self.field(key)
        self._require(f.alias)
        t = self._table_for(f.alias)
        if f.expression_key:
            entry = COMPUTED_EXPRESSIONS.get(f.expression_key)
            if entry is None:
                raise ReportValidationError([ValidationIssue(path=key, message="Unapproved computed expression")])
            return entry[0](t, f.column, self.today)
        if f.column not in t.c:
            raise ReportValidationError([ValidationIssue(path=key, message="Field is not mapped to a valid column")])
        return t.c[f.column]

    def _resolve_for_filter(self, key: str):
        f = self.field(key)
        return self.expr(key), f.data_type

    def from_clause(self):
        frm = self._table_for(self.module.base_alias)
        for alias in self._order:
            j = self.module.joins[alias]
            t = self._table_for(alias)
            parent = self._table_for(j.parent_alias)
            on = t.c[j.child_column] == parent.c[j.parent_column]
            if j.extra_condition:
                on = and_(on, t.c[j.extra_condition["column"]] == j.extra_condition["value"])
            frm = frm.join(t, on, isouter=(j.join_type != "INNER"))
        return frm

    # ---- clauses
    def scope_clause(self) -> ColumnElement | None:
        if self.user is None:
            return None
        parts = []
        if self.user.unit_ids is not None:
            if not self.module.scope_unit:
                pass  # master data without unit dimension is visible to everyone
            else:
                parts.append(self._physical(self.module.scope_unit).in_(sorted(self.user.unit_ids) or [-1]))
        if self.user.contractor_ids is not None and self.module.scope_contractor:
            parts.append(self._physical(self.module.scope_contractor).in_(sorted(self.user.contractor_ids) or [-1]))
        return and_(*parts) if parts else None

    def where_clause(self, config: ReportConfig, search: str | None, search_fields: list[str]) -> ColumnElement | None:
        parts = []
        flt = fs.build_group(config.filters, self._resolve_for_filter, self.today, self.params)
        if flt is not None:
            parts.append(flt)
        scope = self.scope_clause()
        if scope is not None:
            parts.append(scope)
        if search and search.strip():
            pattern = f"%{fs._escape_like(search.strip().lower())}%"
            cols = []
            for k in search_fields:
                f = self.module.fields.get(k)
                if f is None or f.data_type == "boolean":
                    continue
                cols.append(func.lower(cast(self.expr(k), String)).like(pattern, escape="\\"))
            if cols:
                parts.append(or_(*cols))
        return and_(*parts) if parts else None

    def agg_expr(self, a: AggregationConfig) -> ColumnElement:
        if a.field == "*":
            return func.count()
        e = self.expr(a.field)
        fn = a.function
        if fn == "COUNT":
            return func.count(e)
        if fn == "COUNT_DISTINCT":
            return func.count(distinct(e))
        if fn == "SUM":
            return func.coalesce(func.sum(e), 0)
        if fn == "AVG":
            return func.avg(e)
        if fn == "MIN":
            return func.min(e)
        if fn == "MAX":
            return func.max(e)
        raise ReportValidationError([ValidationIssue(path="aggregations", message=f"Unsupported function {fn}")])

    def _order_by(self, sorts: list[SortConfig], allowed_agg: dict[str, ColumnElement]) -> list:
        out = []
        for s in sorts:
            e = allowed_agg.get(s.field)
            if e is None:
                e = self.expr(s.field)
            out.append(e.desc() if s.direction == "desc" else e.asc())
        return out

    # ---- statements
    def build_detail(self, config: ReportConfig, search: str | None = None,
                     sort_override: list[SortConfig] | None = None) -> BuiltQuery:
        keys: list[str] = []
        for c in config.columns:
            if c.visible and c.field not in keys:
                keys.append(c.field)
        for g in config.group_by:
            if g not in keys:
                keys.append(g)
        cols = [self.expr(k).label(k) for k in keys]
        where = self.where_clause(config, search, [k for k in keys])
        order = [self.expr(g).asc() for g in config.group_by]
        sorts = [s for s in (sort_override if sort_override is not None else config.sort) if s.field not in config.group_by]
        order += self._order_by(sorts, {})
        base = self._table_for(self.module.base_alias)
        order.append(base.c.id.asc())  # stable pagination
        stmt = select(*cols).select_from(self.from_clause())
        if where is not None:
            stmt = stmt.where(where)
        count_stmt = select(func.count()).select_from(stmt.subquery())
        stmt = stmt.order_by(*order)
        return BuiltQuery(stmt=stmt, count_stmt=count_stmt, group_keys=list(config.group_by),
                          agg_keys=[a.key for a in config.aggregations], where=where)

    def build_summary(self, config: ReportConfig, search: str | None = None,
                      sort_override: list[SortConfig] | None = None) -> BuiltQuery:
        group_cols = [self.expr(g) for g in config.group_by]
        agg_map: dict[str, ColumnElement] = {}
        for a in config.aggregations:
            agg_map.setdefault(a.key, self.agg_expr(a))
        agg_map["_rows"] = func.count()
        cols = [e.label(k) for e, k in zip(group_cols, config.group_by)] + [e.label(k) for k, e in agg_map.items()]
        where = self.where_clause(config, search, list(config.group_by))
        stmt = select(*cols).select_from(self.from_clause())
        if where is not None:
            stmt = stmt.where(where)
        if group_cols:
            stmt = stmt.group_by(*group_cols)
        having = []
        for h in config.having:
            e = agg_map[h.aggregate]
            having.append({
                "eq": lambda: e == h.value, "neq": lambda: e != h.value, "gt": lambda: e > h.value,
                "lt": lambda: e < h.value, "gte": lambda: e >= h.value, "lte": lambda: e <= h.value,
                "between": lambda: e.between(min(h.value, h.value2), max(h.value, h.value2)),
            }[h.operator]())
        if having:
            stmt = stmt.having(and_(*having))
        count_stmt = select(func.count()).select_from(stmt.subquery())
        sorts = sort_override if sort_override is not None else config.sort
        order = self._order_by([s for s in sorts if s.field in agg_map or s.field in config.group_by], agg_map)
        order += [e.asc() for e in group_cols]
        if order:
            stmt = stmt.order_by(*order)
        return BuiltQuery(stmt=stmt, count_stmt=count_stmt, group_keys=list(config.group_by),
                          agg_keys=list(agg_map.keys()), where=where)

    def build_group_totals(self, config: ReportConfig, level: int, where: ColumnElement | None,
                           restrict_to: list[tuple] | None = None) -> Select:
        """Subtotals for the first `level` group fields (optionally only for the given group keys)."""
        keys = config.group_by[:level]
        gcols = [self.expr(k) for k in keys]
        agg_cols = [self.agg_expr(a).label(a.key) for a in config.aggregations]
        stmt = select(*[e.label(k) for e, k in zip(gcols, keys)], *agg_cols, func.count().label("_rows"))
        stmt = stmt.select_from(self.from_clause())
        conds = [where] if where is not None else []
        if restrict_to:
            ors = []
            for tup in restrict_to[:500]:
                ors.append(and_(*[(e.is_(None) if v is None else e == v) for e, v in zip(gcols, tup)]))
            conds.append(or_(*ors))
        if conds:
            stmt = stmt.where(and_(*conds))
        return stmt.group_by(*gcols)

    def build_grand_total(self, config: ReportConfig, where: ColumnElement | None) -> Select:
        agg_cols = [self.agg_expr(a).label(a.key) for a in config.aggregations]
        stmt = select(*agg_cols, func.count().label("_rows")).select_from(self.from_clause())
        if where is not None:
            stmt = stmt.where(where)
        return stmt

    def distinct_values(self, key: str, search: str | None = None, limit: int = 200) -> Select:
        e = self.expr(key)
        scope = self.scope_clause()  # may add joins, so resolve before building FROM
        stmt = select(e.label("v")).select_from(self.from_clause()).where(e.is_not(None))
        if scope is not None:
            stmt = stmt.where(scope)
        if search:
            stmt = stmt.where(func.lower(cast(e, String)).like(f"%{fs._escape_like(search.lower())}%", escape="\\"))
        return stmt.distinct().order_by(e).limit(limit)
