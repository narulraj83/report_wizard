"""Report execution orchestration, saved-report persistence, access control and logging."""
from __future__ import annotations

import math
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.security import CurrentUser, Perm
from app.models.report import (
    ReportColumnMapping,
    ReportExecutionLog,
    ReportFavorite,
    ReportFilterMapping,
    ReportGroupMapping,
    ReportMaster,
    ReportParameter,
    ReportSortMapping,
    ReportUserPermission,
)
from app.models.user import AppUser
from app.schemas.report_config import (
    AGG_LABELS,
    DisplayRow,
    FilterGroup,
    ReportConfig,
    ReportResult,
    ResultColumn,
    SortConfig,
    ValidationIssue,
    ValidationResult,
)
from app.services import filter_service as fs
from app.services.metadata_service import ModuleMeta, registry
from app.services.query_builder import QueryBuilder, ReportValidationError, validate_config

SUBTOTAL_GROUP_LIMIT = 5000


# =========================================================================== helpers
def norm_value(v: Any) -> Any:
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, Decimal):
        v = float(v)
    if isinstance(v, float):
        return round(v, 2)
    return v


def norm_row(row: dict) -> dict:
    return {k: norm_value(v) for k, v in row.items()}


def get_module_or_error(db: Session, key: str) -> ModuleMeta:
    m = registry.get(db, key)
    if m is None:
        raise ReportValidationError([ValidationIssue(path="module", message=f"Unknown report module '{key}'")])
    return m


def validate(db: Session, config: ReportConfig, user: CurrentUser | None, params: dict | None = None,
             today: date | None = None) -> ValidationResult:
    module = registry.get(db, config.module)
    errors, warnings = validate_config(config, module, user, today=today, params=params)
    return ValidationResult(valid=not errors, errors=errors, warnings=warnings)


def ensure_valid(db: Session, config: ReportConfig, user: CurrentUser | None, params: dict | None = None,
                 today: date | None = None) -> tuple[ModuleMeta, list[str]]:
    module = registry.get(db, config.module)
    errors, warnings = validate_config(config, module, user, today=today, params=params)
    if errors:
        raise ReportValidationError(errors)
    return module, warnings  # type: ignore[return-value]


def result_columns(config: ReportConfig, module: ModuleMeta) -> list[ResultColumn]:
    cols: list[ResultColumn] = []
    if config.is_summary:
        for g in config.group_by:
            f = module.fields[g]
            override = next((c for c in config.columns if c.field == g), None)
            cols.append(ResultColumn(key=g, label=(override.label if override and override.label else f.display_name),
                                     data_type=f.data_type, format=f.format, align=f.align, width=f.width))
        seen = set()
        for a in config.aggregations:
            if a.key in seen:
                continue
            seen.add(a.key)
            cols.append(_agg_column(a, module))
        if not config.aggregations:
            cols.append(ResultColumn(key="_rows", label="Record Count", data_type="integer", kind="aggregate",
                                     format="integer", align="right"))
        return cols
    seen = set()
    for c in config.columns:
        if not c.visible or c.field in seen:
            continue
        seen.add(c.field)
        f = module.fields[c.field]
        cols.append(ResultColumn(key=c.field, label=c.label or f.display_name, data_type=f.data_type,
                                 format=f.format, align=c.align or f.align, width=c.width or f.width))
    return cols


def _agg_column(a, module: ModuleMeta) -> ResultColumn:
    if a.field == "*":
        label, dtype, fmt = a.label or "Record Count", "integer", "integer"
    else:
        f = module.fields[a.field]
        label = a.label or f"{AGG_LABELS[a.function]} of {f.display_name}"
        if a.function in ("COUNT", "COUNT_DISTINCT"):
            dtype, fmt = "integer", "integer"
        elif a.function == "AVG":
            dtype, fmt = "decimal", (f.format if f.format in ("currency", "hours") else "number")
        else:
            dtype, fmt = f.data_type, f.format
    return ResultColumn(key=a.key, label=label, data_type=dtype, kind="aggregate", format=fmt, align="right")


def applied_filter_text(config: ReportConfig, module: ModuleMeta) -> list[str]:
    def label_for(k):
        f = module.fields.get(k)
        return f.display_name if f else k

    out = []
    txt = fs.describe_group(config.filters, label_for)
    if txt:
        out.append(txt)
    for h in config.having:
        out.append(f"{h.aggregate} {h.operator} {h.value}" + (f" and {h.value2}" if h.value2 is not None else ""))
    return out


def _group_key(row: dict, keys: list[str], level: int) -> tuple:
    return tuple(row.get(k) for k in keys[:level])


def compose_display_rows(rows: list[dict], keys: list[str], prev_row: dict | None, next_row: dict | None,
                         totals: dict[int, dict[tuple, dict]], *, headers: bool, subtotal_levels: list[int],
                         defaults: dict[str, Any] | None = None) -> list[DisplayRow]:
    """Interleave group headers / data / subtotal rows. `next_row is None` means end of data."""
    out: list[DisplayRow] = []
    n = len(keys)
    for i, r in enumerate(rows):
        before = rows[i - 1] if i > 0 else prev_row
        if headers:
            for lvl in range(1, n + 1):
                changed = before is None or _group_key(before, keys, lvl) != _group_key(r, keys, lvl)
                if changed or i == 0:
                    for ll in range(lvl, n + 1):
                        cont = i == 0 and before is not None and _group_key(before, keys, ll) == _group_key(r, keys, ll)
                        tot = totals.get(ll, {}).get(_group_key(r, keys, ll))
                        out.append(DisplayRow(kind="header", level=ll, field=keys[ll - 1], value=norm_value(r.get(keys[ll - 1])),
                                              continued=cont, count=(tot or {}).get("_rows")))
                    break
        data = norm_row(r)
        if defaults:
            for k, dv in defaults.items():
                if data.get(k) in (None, ""):
                    data[k] = dv
        out.append(DisplayRow(kind="data", row=data))
        after = rows[i + 1] if i + 1 < len(rows) else next_row
        for lvl in sorted(subtotal_levels, reverse=True):
            if after is None or _group_key(after, keys, lvl) != _group_key(r, keys, lvl):
                gk = _group_key(r, keys, lvl)
                tot = totals.get(lvl, {}).get(gk, {})
                out.append(DisplayRow(
                    kind="subtotal", level=lvl, field=keys[lvl - 1],
                    group={k: norm_value(v) for k, v in zip(keys[:lvl], gk)},
                    values={k: norm_value(v) for k, v in tot.items() if k != "_rows" and k not in keys},
                    count=tot.get("_rows"),
                ))
    return out


def _fetch_totals(db: Session, qb: QueryBuilder, config: ReportConfig, where, levels: list[int],
                  rows: list[dict]) -> dict[int, dict[tuple, dict]]:
    totals: dict[int, dict[tuple, dict]] = {}
    for lvl in levels:
        keys = sorted({_group_key(r, config.group_by, lvl) for r in rows}, key=lambda t: tuple(str(x) for x in t))
        if not keys:
            continue
        stmt = qb.build_group_totals(config, lvl, where, restrict_to=keys if rows is not None else None)
        res = {}
        for m in db.execute(stmt).mappings():
            d = dict(m)
            res[_group_key(d, config.group_by, lvl)] = d
        totals[lvl] = res
    return totals


def _grand_total(db: Session, qb: QueryBuilder, config: ReportConfig, bq) -> dict | None:
    if not config.options.show_grand_total:
        return None
    if config.is_summary and config.having:
        # Totals of the *visible* aggregated rows (HAVING excludes some groups).
        sub = bq.stmt.order_by(None).subquery()
        cols = [func.count().label("_groups")]
        fn_by_key = {a.key: a.function for a in config.aggregations}
        for k, fn in fn_by_key.items():
            c = sub.c[k]
            if fn in ("COUNT", "SUM"):
                cols.append(func.sum(c).label(k))
            elif fn == "MIN":
                cols.append(func.min(c).label(k))
            elif fn == "MAX":
                cols.append(func.max(c).label(k))
        cols.append(func.sum(sub.c["_rows"]).label("_rows"))
        row = db.execute(select(*cols)).mappings().first()
        return norm_row(dict(row)) if row else None
    row = db.execute(qb.build_grand_total(config, bq.where)).mappings().first()
    return norm_row(dict(row)) if row else None


# =========================================================================== execution
def run_report(db: Session, config: ReportConfig, user: CurrentUser | None, *, page: int = 1, page_size: int = 50,
               search: str | None = None, sort_override: list[SortConfig] | None = None,
               params: dict | None = None, today: date | None = None) -> ReportResult:
    t0 = time.perf_counter()
    module, warnings = ensure_valid(db, config, user, params, today)
    if sort_override:
        _check_sort_override(config, module, user, sort_override)
    qb = QueryBuilder(module, user, today=today, params=params)
    summary = config.is_summary
    bq = qb.build_summary(config, search, sort_override) if summary else qb.build_detail(config, search, sort_override)

    total = db.execute(bq.count_stmt).scalar_one()
    offset = (page - 1) * page_size
    grouped = bool(config.group_by) and (not summary or len(config.group_by) > 1)

    if grouped:
        # Fetch one row either side of the page to detect group boundaries.
        q_offset = max(offset - 1, 0)
        q_limit = page_size + (2 if offset > 0 else 1)
        raw = [dict(m) for m in db.execute(bq.stmt.offset(q_offset).limit(q_limit)).mappings()]
        prev_row = raw[0] if offset > 0 and raw else None
        body = raw[1:] if offset > 0 else raw
        next_row = body[page_size] if len(body) > page_size else None
        body = body[:page_size]
        levels = list(range(1, len(config.group_by) + 1)) if not summary else list(range(1, len(config.group_by)))
        sub_levels = levels if config.options.show_subtotals and not (summary and config.having) else []
        totals = _fetch_totals(db, qb, config, bq.where, levels, body) if body else {}
        defaults = {c.field: c.default_value for c in config.columns if c.default_value}
        display = compose_display_rows(body, config.group_by, prev_row, next_row, totals, headers=not summary,
                                       subtotal_levels=sub_levels, defaults=None if summary else defaults)
        rows = [d.row for d in display if d.kind == "data"]
    else:
        raw = [dict(m) for m in db.execute(bq.stmt.offset(offset).limit(page_size)).mappings()]
        rows = [_apply_defaults(norm_row(r), config) for r in raw]
        display = None

    grand = _grand_total(db, qb, config, bq) if (config.aggregations or summary or config.group_by) else None
    return ReportResult(
        columns=result_columns(config, module), rows=rows, display_rows=display, total_rows=total, page=page,
        page_size=page_size, total_pages=max(1, math.ceil(total / page_size)), summary_mode=summary,
        grand_total=grand, applied_filters=applied_filter_text(config, module), warnings=warnings,
        execution_ms=int((time.perf_counter() - t0) * 1000),
    )


def _apply_defaults(row: dict, config: ReportConfig) -> dict:
    for c in config.columns:
        if c.default_value and row.get(c.field) in (None, ""):
            row[c.field] = c.default_value
    return row


def _check_sort_override(config: ReportConfig, module: ModuleMeta, user, sorts: list[SortConfig]) -> None:
    allowed = {a.key for a in config.aggregations} | {"_rows"} | set(config.group_by)
    if not config.is_summary:
        allowed |= {c.field for c in config.columns}
    for s in sorts:
        f = module.fields.get(s.field)
        if s.field not in allowed or (f is not None and not f.sortable):
            raise ReportValidationError([ValidationIssue(path="sort_override", message=f"Cannot sort by '{s.field}'")])


@dataclass
class ExportPayload:
    module: ModuleMeta
    columns: list[ResultColumn]
    items: Iterator[DisplayRow]
    grand_total: dict | None
    applied_filters: list[str]
    total_rows: int
    summary_mode: bool


def stream_report(db: Session, config: ReportConfig, user: CurrentUser | None, *, params: dict | None = None,
                  chunk_size: int = 2000, today: date | None = None) -> ExportPayload:
    """Full (unpaginated) result as an iterator of display rows, fetched in chunks."""
    module, _w = ensure_valid(db, config, user, params, today)
    qb = QueryBuilder(module, user, today=today, params=params)
    summary = config.is_summary
    bq = qb.build_summary(config) if summary else qb.build_detail(config)
    total = db.execute(bq.count_stmt).scalar_one()
    grouped = bool(config.group_by) and (not summary or len(config.group_by) > 1)
    levels = list(range(1, len(config.group_by) + 1)) if not summary else list(range(1, len(config.group_by)))
    sub_levels = levels if grouped and config.options.show_subtotals and not (summary and config.having) else []
    defaults = {c.field: c.default_value for c in config.columns if c.default_value}
    grand = _grand_total(db, qb, config, bq) if (config.aggregations or summary or config.group_by) else None

    def gen() -> Iterator[DisplayRow]:
        offset = 0
        prev_row = None
        pending: list[dict] = []
        while True:
            batch = [dict(m) for m in db.execute(bq.stmt.offset(offset).limit(chunk_size)).mappings()]
            offset += len(batch)
            pending.extend(batch)
            done = len(batch) < chunk_size
            if not grouped:
                for r in pending:
                    yield DisplayRow(kind="data", row=_apply_defaults(norm_row(r), config) if not summary else norm_row(r))
                pending = []
            else:
                # keep the last row back so its successor is known
                if done:
                    body, nxt = pending, None
                else:
                    body, nxt = pending[:-1], pending[-1]
                if body:
                    totals = _fetch_totals(db, qb, config, bq.where, sub_levels or levels, body)
                    yield from compose_display_rows(body, config.group_by, prev_row, nxt, totals, headers=not summary,
                                                    subtotal_levels=sub_levels, defaults=None if summary else defaults)
                    prev_row = body[-1]
                pending = [] if done else [pending[-1]]
            if done:
                break

    return ExportPayload(module=module, columns=result_columns(config, module), items=gen(), grand_total=grand,
                         applied_filters=applied_filter_text(config, module), total_rows=total, summary_mode=summary)


def distinct_values(db: Session, module: ModuleMeta, field_key: str, user: CurrentUser, search: str | None = None):
    qb = QueryBuilder(module, user)
    f = qb.field(field_key)
    if not f.filterable:
        raise ReportValidationError([ValidationIssue(path=field_key, message="Field is not filterable")])
    if (f.lookup or {}).get("type") == "static":
        vals = f.lookup.get("values", [])
        return [v for v in vals if not search or search.lower() in str(v).lower()]
    return [norm_value(r[0]) for r in db.execute(qb.distinct_values(field_key, search))]


# =========================================================================== logging
def log_execution(db: Session, *, user_id: int | None, execution_type: str, status: str, report: ReportMaster | None = None,
                  config: ReportConfig | None = None, row_count: int | None = None, duration_ms: int | None = None,
                  error: str | None = None, schedule_id: int | None = None, export_format: str | None = None,
                  started_at: datetime | None = None, attempt: int = 1) -> ReportExecutionLog:
    log = ReportExecutionLog(
        report_id=report.id if report else None, user_id=user_id, schedule_id=schedule_id,
        execution_type=execution_type, status=status,
        module_key=(config.module if config else (report.module.module_key if report else None)),
        report_name=report.name if report else "Ad-hoc report", row_count=row_count, duration_ms=duration_ms,
        export_format=export_format, error_message=(error or None) and error[:2000],
        started_at=started_at or datetime.now(), finished_at=datetime.now(), attempt=attempt, created_by=user_id,
    )
    db.add(log)
    if report is not None and status == "SUCCESS" and execution_type in ("EXECUTE", "EXPORT", "SCHEDULED"):
        report.execution_count = (report.execution_count or 0) + 1
        report.last_executed_at = datetime.now()
    db.commit()
    return log


# =========================================================================== access control
def _perm_row(db: Session, report: ReportMaster, user: CurrentUser) -> ReportUserPermission | None:
    return db.scalar(select(ReportUserPermission).where(
        ReportUserPermission.report_id == report.id, ReportUserPermission.user_id == user.id,
        ReportUserPermission.is_active.is_(True)))


def access_for(db: Session, report: ReportMaster, user: CurrentUser) -> dict[str, bool]:
    owner = report.owner_id == user.id
    admin = user.is_admin
    open_to_all = report.visibility == "PUBLIC" or report.is_template
    p = _perm_row(db, report, user)
    view = owner or admin or open_to_all or bool(p and p.can_view)
    return {
        "can_view": view,
        "can_edit": owner or admin or bool(p and p.can_edit),
        "can_execute": view and user.has(Perm.REPORT_EXECUTE) and (owner or admin or open_to_all or bool(p and p.can_execute)),
        "can_export": view and user.has(Perm.REPORT_EXPORT) and (owner or admin or open_to_all or bool(p and p.can_export)),
        "can_schedule": view and user.has(Perm.REPORT_SCHEDULE) and (owner or admin or bool(p and p.can_schedule)),
        "can_share": (owner or admin) and user.has(Perm.REPORT_SHARE),
        "can_delete": owner or user.has(Perm.REPORT_DELETE_ANY),
    }


def get_report_for(db: Session, report_id: int, user: CurrentUser, action: str = "can_view") -> tuple[ReportMaster, dict]:
    report = db.get(ReportMaster, report_id)
    if report is None or not report.is_active:
        raise HTTPException(status_code=404, detail="Report not found")
    acc = access_for(db, report, user)
    if not acc["can_view"]:
        raise HTTPException(status_code=404, detail="Report not found")
    if not acc.get(action, False):
        raise HTTPException(status_code=403, detail=f"You do not have permission to {action.replace('can_', '')} this report")
    return report, acc


def visible_reports_query(user: CurrentUser):
    shared_ids = select(ReportUserPermission.report_id).where(
        ReportUserPermission.user_id == user.id, ReportUserPermission.can_view.is_(True),
        ReportUserPermission.is_active.is_(True))
    q = select(ReportMaster).where(ReportMaster.is_active.is_(True))
    if not user.is_admin:
        q = q.where(or_(ReportMaster.owner_id == user.id, ReportMaster.visibility == "PUBLIC",
                        ReportMaster.is_template.is_(True), ReportMaster.id.in_(shared_ids)))
    return q


# =========================================================================== persistence
def sync_mappings(db: Session, report: ReportMaster, config: ReportConfig, module: ModuleMeta, user_id: int) -> None:
    """Normalise the canonical config into the mapping tables."""
    report.columns.clear()
    report.filters.clear()
    report.groups.clear()
    report.sorts.clear()
    db.flush()
    fid = lambda k: module.fields[k].id  # noqa: E731
    for i, c in enumerate(config.columns):
        report.columns.append(ReportColumnMapping(
            field_id=fid(c.field), display_label=c.label, display_order=i, width=c.width, alignment=c.align,
            is_visible=c.visible, default_value=c.default_value, created_by=user_id, modified_by=user_id))
    seq = 0
    for path, logic, item in fs.iter_conditions(config.filters):
        seq += 1
        if isinstance(item, FilterGroup):
            report.filters.append(ReportFilterMapping(group_path=path, logic=item.logic, sequence=seq,
                                                      created_by=user_id))
        else:
            report.filters.append(ReportFilterMapping(
                group_path=path, logic=logic, field_id=fid(item.field), operator=item.operator,
                value_json={"value": item.value, "value2": item.value2}, sequence=seq, created_by=user_id))
    for lvl, g in enumerate(config.group_by, start=1):
        report.groups.append(ReportGroupMapping(field_id=fid(g), level=lvl, show_subtotal=config.options.show_subtotals,
                                                created_by=user_id))
    for i, s in enumerate(config.sort):
        if s.field in module.fields:
            report.sorts.append(ReportSortMapping(field_id=fid(s.field), direction=s.direction.upper(), sequence=i,
                                                  created_by=user_id))
    # report parameters referenced as @param:key in filter values
    existing = {p.param_key: p for p in report.parameters}
    wanted: dict[str, tuple[str, str]] = {}
    for _p, _l, item in fs.iter_conditions(config.filters):
        if isinstance(item, FilterGroup):
            continue
        for v in (item.value, item.value2, *(item.value if isinstance(item.value, list) else [])):
            if isinstance(v, str) and v.startswith("@param:"):
                f = module.fields[item.field]
                wanted[v[7:]] = (f.display_name, f.data_type)
    for k in list(existing):
        if k not in wanted:
            report.parameters.remove(existing[k])
    for k, (label, dtype) in wanted.items():
        if k not in existing:
            report.parameters.append(ReportParameter(param_key=k, label=label, data_type=dtype, is_required=True,
                                                     created_by=user_id))


def serialize_report(db: Session, r: ReportMaster, user: CurrentUser, acc: dict | None = None) -> dict:
    owner = db.get(AppUser, r.owner_id)
    fav = db.scalar(select(ReportFavorite.id).where(ReportFavorite.report_id == r.id, ReportFavorite.user_id == user.id))
    return {
        "id": r.id, "name": r.name, "description": r.description, "category_id": r.category_id,
        "category_name": r.category.name if r.category else None, "module_key": r.module.module_key,
        "module_name": r.module.name, "report_type": r.report_type, "visibility": r.visibility,
        "owner_id": r.owner_id, "owner_name": owner.full_name if owner else None, "config": r.config_json,
        "is_template": r.is_template, "is_draft": r.is_draft, "version": r.version,
        "execution_count": r.execution_count, "last_executed_at": r.last_executed_at,
        "created_at": r.created_at, "modified_at": r.modified_at, "is_favorite": bool(fav),
        "permissions": acc or access_for(db, r, user),
        "parameters": [{"key": p.param_key, "label": p.label, "data_type": p.data_type, "default_value": p.default_value,
                        "required": p.is_required} for p in r.parameters],
    }
