import { useFields } from "@/hooks/useMetadata";
import type { ReportConfig } from "@/types";
import { aggLabel, describeFilter } from "@/utils/config";
import { MODULE_LABEL } from "@/utils/format";

/** Human-readable rendering of a report configuration (used to confirm AI output). */
export function ConfigSummary({ config }: { config: ReportConfig }) {
  const { byKey } = useFields(config.module);
  const name = (k: string) => byKey[k]?.display_name ?? k;
  const rows: [string, string][] = [
    ["Module", MODULE_LABEL[config.module] ?? config.module],
    ["Report type", config.report_type],
  ];
  if (config.columns.length) rows.push(["Columns", config.columns.filter((c) => c.visible !== false).map((c) => c.label || name(c.field)).join(", ")]);
  const f = describeFilter(config.filters, byKey);
  rows.push(["Filters", f || "None"]);
  if (config.group_by.length) rows.push(["Group by", config.group_by.map(name).join(" › ")]);
  if (config.aggregations.length) rows.push(["Aggregations", config.aggregations.map((a) => aggLabel(a, byKey)).join(", ")]);
  if (config.having?.length) rows.push(["Group condition", config.having.map((h) => `${h.aggregate} ${h.operator} ${h.value}`).join(", ")]);
  if (config.sort.length) rows.push(["Sort", config.sort.map((s) => `${name(s.field)} ${s.direction}`).join(", ")]);
  if (config.chart?.type && config.chart.type !== "none") rows.push(["Chart", `${config.chart.type} of ${name(config.chart.x_field ?? "")}`]);
  return (
    <dl className="grid grid-cols-[120px_1fr] gap-x-3 gap-y-1.5 text-sm" data-testid="config-summary">
      {rows.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-muted-foreground">{k}</dt>
          <dd className="font-medium">{v}</dd>
        </div>
      ))}
    </dl>
  );
}
