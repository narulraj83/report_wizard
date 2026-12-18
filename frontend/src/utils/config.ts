import type {
  AggregationConfig,
  DataType,
  FieldInfo,
  FilterCondition,
  FilterGroup,
  Operator,
  ReportConfig,
} from "@/types";

let seq = 0;
export const uid = () => `n${Date.now().toString(36)}${(seq++).toString(36)}`;

export const OPERATOR_LABELS: Record<Operator, string> = {
  eq: "Equals", neq: "Not Equals", contains: "Contains", not_contains: "Does Not Contain", starts_with: "Starts With",
  ends_with: "Ends With", gt: "Greater Than", lt: "Less Than", gte: "Greater Than or Equal", lte: "Less Than or Equal",
  between: "Between", in: "IN", not_in: "NOT IN", is_empty: "Is Empty", is_not_empty: "Is Not Empty",
};
export const AGG_LABELS: Record<string, string> = {
  COUNT: "Count", COUNT_DISTINCT: "Distinct Count", SUM: "Sum", AVG: "Average", MIN: "Min", MAX: "Max",
};
export const VALUELESS: Operator[] = ["is_empty", "is_not_empty"];
export const LIST_OPS: Operator[] = ["in", "not_in"];

export const DATE_TOKENS: { value: string; label: string }[] = [
  { value: "@today", label: "Today" },
  { value: "@today-7", label: "7 days ago" },
  { value: "@today-30", label: "30 days ago" },
  { value: "@today+30", label: "30 days from today" },
  { value: "@today+60", label: "60 days from today" },
  { value: "@month_start", label: "Start of this month" },
  { value: "@month_end", label: "End of this month" },
  { value: "@prev_month_start", label: "Start of last month" },
  { value: "@prev_month_end", label: "End of last month" },
  { value: "@year_start", label: "Start of this year" },
];

export function emptyFilterGroup(logic: "AND" | "OR" = "AND"): FilterGroup {
  return { type: "group", logic, conditions: [], _id: uid() };
}

export function emptyConfig(module = ""): ReportConfig {
  return {
    module, report_type: "TABULAR", columns: [], filters: emptyFilterGroup(), group_by: [], sort: [], aggregations: [],
    having: [], options: { show_subtotals: true, show_grand_total: true }, chart: { type: "none", x_field: null, y_fields: [] },
  };
}

/** Fill defaults and attach client ids to filter nodes (for React keys). */
export function normalizeConfig(c: Partial<ReportConfig> & { module: string }): ReportConfig {
  const base = emptyConfig(c.module);
  const withIds = (g: FilterGroup): FilterGroup => ({
    ...g, _id: g._id ?? uid(),
    conditions: (g.conditions ?? []).map((x) => (x.type === "group" ? withIds(x) : { ...x, _id: x._id ?? uid() })),
  });
  return {
    ...base, ...c,
    columns: c.columns ?? [],
    filters: withIds(c.filters ?? base.filters),
    group_by: c.group_by ?? [], sort: c.sort ?? [], aggregations: c.aggregations ?? [], having: c.having ?? [],
    options: { ...base.options, ...(c.options ?? {}) },
    chart: { ...base.chart, ...(c.chart ?? {}) },
  };
}

export const aggKey = (a: Pick<AggregationConfig, "field" | "function">) =>
  `${a.function.toLowerCase()}__${a.field === "*" ? "all" : a.field}`;

export function aggLabel(a: AggregationConfig, fields: Record<string, FieldInfo>) {
  if (a.label) return a.label;
  if (a.field === "*") return "Record Count";
  return `${AGG_LABELS[a.function]} of ${fields[a.field]?.display_name ?? a.field}`;
}

export function defaultOperator(t: DataType): Operator {
  if (t === "string") return "eq";
  if (t === "date" || t === "datetime") return "between";
  if (t === "boolean") return "eq";
  return "gt";
}

export function isSummary(c: ReportConfig) {
  return c.report_type === "SUMMARY" || (c.report_type === "CHART" && c.group_by.length > 0 && c.aggregations.length > 0);
}

export function countConditions(g: FilterGroup): number {
  return g.conditions.reduce((n, x) => n + (x.type === "group" ? countConditions(x) : 1), 0);
}

export function describeFilter(g: FilterGroup, fields: Record<string, FieldInfo>, depth = 0): string {
  const parts = g.conditions.map((x) => {
    if (x.type === "group") {
      const inner = describeFilter(x, fields, depth + 1);
      return inner ? `(${inner})` : "";
    }
    return describeCondition(x, fields);
  }).filter(Boolean);
  return parts.join(` ${g.logic} `);
}

export function describeValue(v: unknown): string {
  if (Array.isArray(v)) return v.map(describeValue).join(", ");
  if (typeof v === "string") {
    const t = DATE_TOKENS.find((d) => d.value === v);
    if (t) return t.label;
    if (v.startsWith("@today")) return `today ${v.slice(6).replace("+", "+ ").replace("-", "- ")} days`;
  }
  return String(v ?? "");
}

export function describeCondition(c: FilterCondition, fields: Record<string, FieldInfo>) {
  const name = fields[c.field]?.display_name ?? c.field;
  const op = OPERATOR_LABELS[c.operator];
  if (VALUELESS.includes(c.operator)) return `${name} ${op}`;
  if (c.operator === "between") return `${name} Between ${describeValue(c.value)} and ${describeValue(c.value2)}`;
  if (LIST_OPS.includes(c.operator)) return `${name} ${op} (${describeValue(c.value)})`;
  return `${name} ${op} ${describeValue(c.value)}`;
}

/** Ensure the visible columns of a detail report include nothing unknown to the module. */
export function pruneConfig(c: ReportConfig, fields: Record<string, FieldInfo>): ReportConfig {
  const known = (k: string) => k === "*" || !!fields[k];
  const pruneGroup = (g: FilterGroup): FilterGroup => ({
    ...g,
    conditions: g.conditions
      .map((x) => (x.type === "group" ? pruneGroup(x) : x))
      .filter((x) => (x.type === "group" ? true : known(x.field))),
  });
  const aggregations = c.aggregations.filter((a) => known(a.field));
  const aggKeys = new Set([...aggregations.map(aggKey), "_rows"]);
  return {
    ...c,
    columns: c.columns.filter((x) => known(x.field)),
    group_by: c.group_by.filter(known),
    aggregations,
    sort: c.sort.filter((s) => aggKeys.has(s.field) || known(s.field)),
    having: c.having.filter((h) => aggKeys.has(h.aggregate)),
    chart: { ...c.chart, y_fields: c.chart.y_fields.filter((y) => aggKeys.has(y)) },
    filters: pruneGroup(c.filters),
  };
}
