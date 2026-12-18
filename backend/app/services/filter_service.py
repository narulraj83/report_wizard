"""Filter value resolution, type coercion and operator -> SQLAlchemy expression mapping.

All values are passed to SQL as bound parameters. LIKE wildcards supplied by users are escaped.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, false, func, not_, or_, true
from sqlalchemy.sql.elements import ColumnElement

from app.schemas.report_config import OPERATOR_LABELS, FilterCondition, FilterGroup

MAX_FILTER_DEPTH = 5
MAX_FILTER_CONDITIONS = 60
MAX_IN_VALUES = 500

VALUELESS = {"is_empty", "is_not_empty"}
LIST_OPS = {"in", "not_in"}
TEXT_PATTERN_OPS = {"contains", "not_contains", "starts_with", "ends_with"}

_TOKEN_RE = re.compile(
    r"^@(today|week_start|month_start|month_end|prev_month_start|prev_month_end|year_start|year_end|"
    r"current_month|prev_month|next_month)([+-]\d{1,4})?$"
)
_PARAM_RE = re.compile(r"^@param:([a-z][a-z0-9_]{0,59})$")

DYNAMIC_TOKENS = {
    "@today": "Today", "@today+30": "30 days from today", "@today-30": "30 days ago",
    "@week_start": "Start of this week", "@month_start": "Start of this month", "@month_end": "End of this month",
    "@prev_month_start": "Start of previous month", "@prev_month_end": "End of previous month",
    "@year_start": "Start of this year", "@current_month": "Current month (YYYY-MM)",
    "@prev_month": "Previous month (YYYY-MM)",
}


class FilterValueError(ValueError):
    pass


def _add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y = d.year + m // 12
    m = m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def resolve_token(value: Any, today: date, params: dict[str, Any] | None = None) -> Any:
    """Resolve dynamic tokens (@today+30, @month_start, @param:x) to concrete values."""
    if not isinstance(value, str):
        return value
    v = value.strip()
    pm = _PARAM_RE.match(v)
    if pm:
        key = pm.group(1)
        if params is None or key not in params:
            raise FilterValueError(f"Report parameter '{key}' was not supplied")
        return resolve_token(params[key], today, None)
    m = _TOKEN_RE.match(v)
    if not m:
        return value
    token, off = m.group(1), int(m.group(2) or 0)
    month_start = today.replace(day=1)
    if token == "today":
        return today + timedelta(days=off)
    if token == "week_start":
        return today - timedelta(days=today.weekday()) + timedelta(days=off)
    if token == "month_start":
        return _add_months(month_start, off)
    if token == "month_end":
        ms = _add_months(month_start, off)
        return ms.replace(day=calendar.monthrange(ms.year, ms.month)[1])
    if token == "prev_month_start":
        return _add_months(month_start, -1 + off)
    if token == "prev_month_end":
        return month_start - timedelta(days=1)
    if token == "year_start":
        return date(today.year + off, 1, 1)
    if token == "year_end":
        return date(today.year + off, 12, 31)
    if token == "current_month":
        return _add_months(month_start, off).strftime("%Y-%m")
    if token == "prev_month":
        return _add_months(month_start, -1 + off).strftime("%Y-%m")
    if token == "next_month":
        return _add_months(month_start, 1 + off).strftime("%Y-%m")
    return value  # pragma: no cover


def coerce(value: Any, data_type: str, today: date, params: dict | None = None) -> Any:
    value = resolve_token(value, today, params)
    if value is None or value == "":
        raise FilterValueError("A value is required")
    try:
        if data_type == "integer":
            if isinstance(value, bool):
                raise ValueError
            return int(float(value))
        if data_type == "decimal":
            if isinstance(value, bool):
                raise ValueError
            return float(value)
        if data_type == "date":
            if isinstance(value, datetime):
                return value.date()
            if isinstance(value, date):
                return value
            return date.fromisoformat(str(value)[:10])
        if data_type == "datetime":
            if isinstance(value, datetime):
                return value
            if isinstance(value, date):
                return datetime(value.year, value.month, value.day)
            s = str(value).replace("Z", "")
            return datetime.fromisoformat(s) if "T" in s or " " in s else datetime.fromisoformat(s + "T00:00:00")
        if data_type == "boolean":
            if isinstance(value, bool):
                return value
            s = str(value).strip().lower()
            if s in ("true", "1", "yes", "y"):
                return True
            if s in ("false", "0", "no", "n"):
                return False
            raise ValueError
        s = str(value)
        if len(s) > 200:
            raise FilterValueError("Text values are limited to 200 characters")
        return s
    except FilterValueError:
        raise
    except (ValueError, TypeError):
        raise FilterValueError(f"'{value}' is not a valid {data_type} value")


def as_list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    return [value]


def check_condition(cond: FilterCondition, data_type: str, today: date, params: dict | None) -> None:
    """Raise FilterValueError if the condition's values are unusable."""
    op = cond.operator
    if op in VALUELESS:
        return
    if op in LIST_OPS:
        vals = as_list(cond.value)
        if not vals:
            raise FilterValueError("Select at least one value")
        if len(vals) > MAX_IN_VALUES:
            raise FilterValueError(f"At most {MAX_IN_VALUES} values are allowed")
        for v in vals:
            coerce(v, data_type, today, params)
        return
    coerce(cond.value, data_type, today, params)
    if op == "between":
        coerce(cond.value2, data_type, today, params)


def _escape_like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def build_condition(expr: ColumnElement, data_type: str, cond: FilterCondition, today: date,
                    params: dict | None) -> ColumnElement:
    op = cond.operator
    is_text = data_type == "string"
    target = func.lower(expr) if is_text else expr

    def val(v):
        x = coerce(v, data_type, today, params)
        return x.lower() if is_text else x

    if op == "is_empty":
        return or_(expr.is_(None), expr == "") if is_text else expr.is_(None)
    if op == "is_not_empty":
        return and_(expr.is_not(None), expr != "") if is_text else expr.is_not(None)
    if op == "eq":
        return target == val(cond.value)
    if op == "neq":
        return or_(expr.is_(None), target != val(cond.value))
    if op in TEXT_PATTERN_OPS:
        s = _escape_like(str(val(cond.value)))
        pattern = {"contains": f"%{s}%", "not_contains": f"%{s}%", "starts_with": f"{s}%", "ends_with": f"%{s}"}[op]
        like = target.like(pattern, escape="\\")
        return or_(expr.is_(None), not_(like)) if op == "not_contains" else like
    if op == "gt":
        return expr > val(cond.value)
    if op == "lt":
        return expr < val(cond.value)
    if op == "gte":
        return expr >= val(cond.value)
    if op == "lte":
        return expr <= val(cond.value)
    if op == "between":
        lo, hi = val(cond.value), val(cond.value2)
        if lo > hi:
            lo, hi = hi, lo
        if data_type == "datetime" and isinstance(hi, datetime) and hi.time() == datetime.min.time():
            hi = hi + timedelta(days=1) - timedelta(microseconds=1)  # inclusive end-of-day
        return expr.between(lo, hi)
    if op == "in":
        return target.in_([val(v) for v in as_list(cond.value)])
    if op == "not_in":
        return or_(expr.is_(None), target.not_in([val(v) for v in as_list(cond.value)]))
    raise FilterValueError(f"Unsupported operator '{op}'")  # pragma: no cover


def build_group(group: FilterGroup, resolve_expr, today: date, params: dict | None) -> ColumnElement | None:
    """Recursively translate a FilterGroup tree into a SQL boolean expression."""
    parts: list[ColumnElement] = []
    for item in group.conditions:
        if isinstance(item, FilterGroup):
            sub = build_group(item, resolve_expr, today, params)
            if sub is not None:
                parts.append(sub)
        else:
            expr, data_type = resolve_expr(item.field)
            parts.append(build_condition(expr, data_type, item, today, params))
    if not parts:
        return None
    if len(parts) == 1:
        return parts[0]
    return and_(*parts) if group.logic == "AND" else or_(*parts)


def count_conditions(group: FilterGroup, depth: int = 1) -> tuple[int, int]:
    """Return (condition_count, max_depth)."""
    total, max_depth = 0, depth
    for item in group.conditions:
        if isinstance(item, FilterGroup):
            c, d = count_conditions(item, depth + 1)
            total += c
            max_depth = max(max_depth, d)
        else:
            total += 1
    return total, max_depth


def iter_conditions(group: FilterGroup, path: str = "0"):
    """Yield (path, logic, condition-or-group) for every node - used for flattening/validation."""
    for i, item in enumerate(group.conditions):
        p = f"{path}.{i}"
        yield p, group.logic, item
        if isinstance(item, FilterGroup):
            yield from iter_conditions(item, p)


def describe_group(group: FilterGroup, label_for, depth: int = 0) -> str:
    parts = []
    for item in group.conditions:
        if isinstance(item, FilterGroup):
            inner = describe_group(item, label_for, depth + 1)
            if inner:
                parts.append(f"({inner})")
        else:
            parts.append(describe_condition(item, label_for))
    return f" {group.logic} ".join(parts)


def _fmt_val(v: Any) -> str:
    if isinstance(v, str) and v in DYNAMIC_TOKENS:
        return DYNAMIC_TOKENS[v]
    if isinstance(v, list):
        return ", ".join(_fmt_val(x) for x in v)
    return str(v)


def describe_condition(c: FilterCondition, label_for) -> str:
    label = label_for(c.field)
    op = OPERATOR_LABELS.get(c.operator, c.operator)
    if c.operator in VALUELESS:
        return f"{label} {op}"
    if c.operator == "between":
        return f"{label} Between {_fmt_val(c.value)} and {_fmt_val(c.value2)}"
    if c.operator in LIST_OPS:
        return f"{label} {op} ({_fmt_val(as_list(c.value))})"
    return f"{label} {op} {_fmt_val(c.value)}"


__all__ = [
    "FilterValueError", "build_group", "build_condition", "check_condition", "coerce", "resolve_token",
    "count_conditions", "iter_conditions", "describe_group", "DYNAMIC_TOKENS", "true", "false",
]
