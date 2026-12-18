# Metadata registry

Reports can only use what is registered in these tables:

| Table | Purpose |
|-------|---------|
| `report_module_master` | Reportable module: base table, scope columns (`scope_unit_field`, `scope_contractor_field`), default sort |
| `report_field_master` | Field key, label, category, data type, physical `alias.column` **or** computed expression key, capability flags (filter, sort, group, aggregate), sensitive flag, format, lookup source, synonyms for AI |
| `report_join_master` | Approved joins: alias, target table, parent alias, ON columns, join type, optional extra condition |
| `report_category` | Report categories |

Definitions live in [`backend/app/utils/metadata_definitions.py`](../backend/app/utils/metadata_definitions.py).
`seed_metadata` upserts them, so adding a field is a code change followed by `python -m app.utils.init_db`.
Administrators can rename fields and toggle their flags at runtime in **Administration → Metadata**. The registry
cache is invalidated immediately.

## Adding a field

```python
# f(key, label, alias, column, data_type, category, **flags)
f("esic_number", "ESIC Number", "e", "esic_number", "string", "Statutory",
  sensitive=True, synonyms="esi number,esic")
f("service_days", "Service (Days)", "e", "doj", "integer", "Employee", expr="days_since", agg=True)
```

* `alias` must be the module's base alias or an approved join alias declared with `j(...)`.
* Computed fields set `expr=` to one of the approved expressions applied to the column: `days_until`, `days_since`,
  `years_since`, `year_month`, `licence_status`, `days_overdue`. They are defined in `query_builder.COMPUTED_EXPRESSIONS`.
* Only tables listed in `models.REPORTABLE_TABLES` can be joined.

## Adding a module
Add an entry to `MODULES` with its base table and alias, scope fields, joins and fields, then re-run `init_db`.
The wizard, the AI catalogue, validation and scope enforcement pick up the new module automatically.
