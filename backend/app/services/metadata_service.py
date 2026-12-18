"""Metadata registry access.

Loads approved modules, fields and joins from the report_*_master tables into immutable
in-memory structures used by the query builder. The cache is invalidated whenever an
administrator changes metadata.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.security import CurrentUser, Perm
from app.models.report import ReportFieldMaster, ReportJoinMaster, ReportModuleMaster

NUMERIC_TYPES = {"integer", "decimal"}
ORDERED_TYPES = NUMERIC_TYPES | {"date", "datetime"}

OPERATORS_BY_TYPE: dict[str, list[str]] = {
    "string": ["eq", "neq", "contains", "not_contains", "starts_with", "ends_with", "in", "not_in", "is_empty",
               "is_not_empty"],
    "integer": ["eq", "neq", "gt", "lt", "gte", "lte", "between", "in", "not_in", "is_empty", "is_not_empty"],
    "decimal": ["eq", "neq", "gt", "lt", "gte", "lte", "between", "is_empty", "is_not_empty"],
    "date": ["eq", "neq", "gt", "lt", "gte", "lte", "between", "is_empty", "is_not_empty"],
    "datetime": ["gt", "lt", "gte", "lte", "between", "is_empty", "is_not_empty"],
    "boolean": ["eq", "neq", "is_empty", "is_not_empty"],
}


def aggregations_for(data_type: str, aggregatable: bool) -> list[str]:
    funcs = ["COUNT", "COUNT_DISTINCT"]
    if aggregatable and data_type in NUMERIC_TYPES:
        funcs += ["SUM", "AVG", "MIN", "MAX"]
    elif data_type in ("date", "datetime"):
        funcs += ["MIN", "MAX"]
    return funcs


@dataclass(frozen=True)
class FieldMeta:
    id: int
    key: str
    display_name: str
    category: str | None
    alias: str | None
    column: str | None
    expression_key: str | None
    data_type: str
    filterable: bool
    sortable: bool
    groupable: bool
    aggregatable: bool
    sensitive: bool
    is_default: bool
    lookup: dict | None
    format: str | None
    width: int | None
    align: str | None
    synonyms: tuple[str, ...]
    description: str | None
    display_order: int

    @property
    def operators(self) -> list[str]:
        return OPERATORS_BY_TYPE.get(self.data_type, OPERATORS_BY_TYPE["string"])

    @property
    def aggregations(self) -> list[str]:
        return aggregations_for(self.data_type, self.aggregatable)


@dataclass(frozen=True)
class JoinMeta:
    alias: str
    table: str
    parent_alias: str
    parent_column: str
    child_column: str
    join_type: str
    extra_condition: dict | None


@dataclass
class ModuleMeta:
    id: int
    key: str
    name: str
    description: str | None
    base_table: str
    base_alias: str
    scope_unit: str | None
    scope_contractor: str | None
    icon: str | None
    display_order: int
    fields: dict[str, FieldMeta] = field(default_factory=dict)
    joins: dict[str, JoinMeta] = field(default_factory=dict)

    def visible_fields(self, user: CurrentUser | None) -> list[FieldMeta]:
        allowed = user is None or user.has(Perm.SENSITIVE_VIEW)
        return sorted(
            (f for f in self.fields.values() if allowed or not f.sensitive), key=lambda f: f.display_order
        )

    def field_by_id(self, field_id: int) -> FieldMeta | None:
        return next((f for f in self.fields.values() if f.id == field_id), None)


class MetadataRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._modules: dict[str, ModuleMeta] | None = None

    def invalidate(self) -> None:
        with self._lock:
            self._modules = None

    def load(self, db: Session) -> dict[str, ModuleMeta]:
        with self._lock:
            if self._modules is not None:
                return self._modules
            modules: dict[str, ModuleMeta] = {}
            rows = db.scalars(
                select(ReportModuleMaster)
                .where(ReportModuleMaster.is_active.is_(True))
                .options(selectinload(ReportModuleMaster.fields), selectinload(ReportModuleMaster.joins))
                .order_by(ReportModuleMaster.display_order)
            ).all()
            for m in rows:
                mm = ModuleMeta(
                    id=m.id, key=m.module_key, name=m.name, description=m.description, base_table=m.base_table,
                    base_alias=m.base_alias, scope_unit=m.scope_unit_field, scope_contractor=m.scope_contractor_field,
                    icon=m.icon, display_order=m.display_order,
                )
                for fr in m.fields:
                    if not fr.is_active:
                        continue
                    mm.fields[fr.field_key] = _to_field(fr)
                for jr in m.joins:
                    if not jr.is_active:
                        continue
                    mm.joins[jr.alias] = JoinMeta(
                        alias=jr.alias, table=jr.table_name, parent_alias=jr.parent_alias,
                        parent_column=jr.parent_column, child_column=jr.child_column,
                        join_type=(jr.join_type or "LEFT").upper(), extra_condition=jr.extra_condition,
                    )
                modules[m.module_key] = mm
            self._modules = modules
            return modules

    def get(self, db: Session, module_key: str) -> ModuleMeta | None:
        return self.load(db).get(module_key)

    def by_id(self, db: Session, module_id: int) -> ModuleMeta | None:
        return next((m for m in self.load(db).values() if m.id == module_id), None)


def _to_field(fr: ReportFieldMaster) -> FieldMeta:
    return FieldMeta(
        id=fr.id, key=fr.field_key, display_name=fr.display_name, category=fr.field_category,
        alias=fr.table_alias, column=fr.column_name, expression_key=fr.expression_key, data_type=fr.data_type,
        filterable=fr.is_filterable, sortable=fr.is_sortable, groupable=fr.is_groupable,
        aggregatable=fr.is_aggregatable, sensitive=fr.is_sensitive, is_default=fr.is_default,
        lookup=fr.lookup_config, format=fr.format, width=fr.default_width, align=fr.default_align,
        synonyms=tuple(s.strip().lower() for s in (fr.synonyms or "").split(",") if s.strip()),
        description=fr.description, display_order=fr.display_order,
    )


registry = MetadataRegistry()


# ---------------------------------------------------------------- serialisers
def module_to_dict(m: ModuleMeta, user: CurrentUser | None = None) -> dict:
    return {
        "id": m.id, "key": m.key, "name": m.name, "description": m.description, "icon": m.icon,
        "field_count": len(m.visible_fields(user)),
    }


def field_to_dict(f: FieldMeta) -> dict:
    # Physical table/column names are intentionally NOT exposed to clients.
    return {
        "id": f.id, "key": f.key, "display_name": f.display_name, "category": f.category, "data_type": f.data_type,
        "filterable": f.filterable, "sortable": f.sortable, "groupable": f.groupable, "aggregatable": f.aggregatable,
        "sensitive": f.sensitive, "is_default": f.is_default, "format": f.format, "width": f.width, "align": f.align,
        "operators": f.operators, "aggregations": f.aggregations, "description": f.description,
        "lookup": (f.lookup or {}).get("type"),
        "lookup_values": (f.lookup or {}).get("values") if (f.lookup or {}).get("type") == "static" else None,
    }


def join_to_dict(j: JoinMeta, module: ModuleMeta) -> dict:
    # Expose relationship *names* only, never column-level join conditions.
    return {"alias": j.alias, "entity": j.table.replace("_", " ").title(), "join_type": j.join_type,
            "parent": module.base_alias if j.parent_alias == module.base_alias else j.parent_alias}
