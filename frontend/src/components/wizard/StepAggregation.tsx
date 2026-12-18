import { BarChart3, LineChart, PieChart, Plus, Sigma, SquareStack, Trash2 } from "lucide-react";
import { Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Checkbox, Input, Select, Switch } from "@/components/ui";
import type { AggFunction, ChartConfig, HavingCondition } from "@/types";
import { AGG_LABELS, aggKey, aggLabel, isSummary } from "@/utils/config";
import type { StepProps } from "./types";

const CHARTS: { v: ChartConfig["type"]; label: string; icon: typeof BarChart3 }[] = [
  { v: "none", label: "No chart", icon: SquareStack }, { v: "bar", label: "Bar", icon: BarChart3 },
  { v: "line", label: "Line", icon: LineChart }, { v: "pie", label: "Pie", icon: PieChart }, { v: "kpi", label: "KPI cards", icon: Sigma },
];
const HAVING_OPS: HavingCondition["operator"][] = ["gt", "gte", "lt", "lte", "eq", "neq", "between"];
const HAVING_LABEL: Record<string, string> = { gt: ">", gte: "≥", lt: "<", lte: "≤", eq: "=", neq: "≠", between: "between" };

export function StepAggregation({ config, setConfig, fields, byKey }: StepProps) {
  const summary = isSummary(config);
  const aggKeys = config.aggregations.map(aggKey);
  const addAgg = () => {
    const numeric = fields.find((f) => f.aggregatable && (f.data_type === "decimal" || f.data_type === "integer") &&
      !config.aggregations.some((a) => a.field === f.key && a.function === "SUM"));
    setConfig((c) => ({ ...c, aggregations: [...c.aggregations, numeric ? { field: numeric.key, function: "SUM", label: null }
      : { field: "*", function: "COUNT", label: null }] }));
  };
  const setAgg = (i: number, patch: Partial<{ field: string; function: AggFunction; label: string | null }>) =>
    setConfig((c) => ({ ...c, aggregations: c.aggregations.map((a, j) => {
      if (j !== i) return a;
      const n = { ...a, ...patch };
      if (patch.field !== undefined) {
        const allowed = patch.field === "*" ? ["COUNT"] : byKey[patch.field]?.aggregations ?? ["COUNT"];
        if (!allowed.includes(n.function)) n.function = allowed[0] as AggFunction;
      }
      return n;
    }) }));
  const removeAgg = (i: number) => setConfig((c) => {
    const removed = aggKey(c.aggregations[i]);
    return { ...c, aggregations: c.aggregations.filter((_, j) => j !== i),
      having: c.having.filter((h) => h.aggregate !== removed), sort: c.sort.filter((s) => s.field !== removed),
      chart: { ...c.chart, y_fields: c.chart.y_fields.filter((y) => y !== removed) } };
  });
  const chartX = config.group_by;
  const chartY = [...aggKeys, ...(config.aggregations.length ? [] : ["_rows"])];

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card className="lg:col-span-2">
        <CardHeader>
          <CardTitle>Output mode</CardTitle>
          <CardDescription>Detail reports list every row (with group subtotals); summary reports return one row per group – like a pivot table.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center gap-4">
          <div className="inline-flex overflow-hidden rounded-md border" role="radiogroup" aria-label="Output mode">
            {([["detail", "Detail rows"], ["summary", "Summary (grouped totals)"]] as const).map(([k, l]) => (
              <button key={k} type="button" role="radio" aria-checked={(k === "summary") === summary}
                onClick={() => setConfig((c) => ({ ...c, report_type: k === "summary" ? (c.report_type === "CHART" ? "CHART" : "SUMMARY") : (c.group_by.length ? "GROUPED" : "TABULAR"),
                  aggregations: k === "summary" && !c.aggregations.length ? [{ field: "*", function: "COUNT", label: null }] : c.aggregations }))}
                className={`px-4 py-1.5 text-sm ${(k === "summary") === summary ? "bg-primary text-white" : "hover:bg-slate-50"}`}>{l}</button>
            ))}
          </div>
          {summary && !config.group_by.length && <span className="text-xs text-amber-700">Tip: add a group level in step 4 (e.g. Unit) for unit-wise totals.</span>}
          <Switch checked={config.options.show_grand_total} onChange={(v) => setConfig((c) => ({ ...c, options: { ...c.options, show_grand_total: v } }))} label="Show grand total" />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2"><Sigma className="h-4 w-4" /> Aggregations</CardTitle>
          <CardDescription>COUNT, DISTINCT COUNT, SUM, AVG, MIN, MAX – used for subtotals, grand totals and summary columns.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-2">
          {config.aggregations.map((a, i) => {
            const allowed = a.field === "*" ? (["COUNT"] as AggFunction[]) : byKey[a.field]?.aggregations ?? ["COUNT"];
            return (
              <div key={i} className="grid grid-cols-[110px_1fr_1fr_auto] items-center gap-2" data-testid="aggregation-row">
                <Select aria-label={`Function ${i + 1}`} value={a.function} onChange={(e) => setAgg(i, { function: e.target.value as AggFunction })}>
                  {allowed.map((fn) => <option key={fn} value={fn}>{AGG_LABELS[fn]}</option>)}
                </Select>
                <Select aria-label={`Aggregate field ${i + 1}`} value={a.field} onChange={(e) => setAgg(i, { field: e.target.value })}>
                  <option value="*">All records (*)</option>
                  {fields.map((f) => <option key={f.key} value={f.key}>{f.display_name}</option>)}
                </Select>
                <Input aria-label={`Aggregate label ${i + 1}`} placeholder={aggLabel({ ...a, label: null }, byKey)} value={a.label ?? ""} onChange={(e) => setAgg(i, { label: e.target.value || null })} />
                <Button variant="ghost" size="icon" aria-label="Remove aggregation" onClick={() => removeAgg(i)}><Trash2 /></Button>
              </div>
            );
          })}
          {!config.aggregations.length && <p className="text-sm text-muted-foreground">No aggregations.</p>}
          <div className="flex gap-2">
            <Button variant="outline" size="sm" onClick={addAgg}><Plus /> Add aggregation</Button>
            {!config.aggregations.some((a) => a.field === "*") && (
              <Button variant="outline" size="sm" onClick={() => setConfig((c) => ({ ...c, aggregations: [{ field: "*", function: "COUNT", label: null }, ...c.aggregations] }))}>+ Record count</Button>
            )}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Group conditions (HAVING)</CardTitle>
          <CardDescription>Keep only groups whose aggregate matches, e.g. contractors with Count &gt; 5. Summary mode only.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-2">
          {config.having.map((h, i) => (
            <div key={i} className="flex items-center gap-2" data-testid="having-row">
              <Select aria-label="Having aggregate" value={h.aggregate} onChange={(e) => setConfig((c) => ({ ...c, having: c.having.map((x, j) => (j === i ? { ...x, aggregate: e.target.value } : x)) }))}>
                {config.aggregations.map((a) => <option key={aggKey(a)} value={aggKey(a)}>{aggLabel(a, byKey)}</option>)}
              </Select>
              <Select aria-label="Having operator" className="w-28" value={h.operator} onChange={(e) => setConfig((c) => ({ ...c, having: c.having.map((x, j) => (j === i ? { ...x, operator: e.target.value as HavingCondition["operator"] } : x)) }))}>
                {HAVING_OPS.map((o) => <option key={o} value={o}>{HAVING_LABEL[o]}</option>)}
              </Select>
              <Input aria-label="Having value" type="number" className="w-24" value={h.value} onChange={(e) => setConfig((c) => ({ ...c, having: c.having.map((x, j) => (j === i ? { ...x, value: Number(e.target.value) } : x)) }))} />
              {h.operator === "between" && <Input aria-label="Having second value" type="number" className="w-24" value={h.value2 ?? ""} onChange={(e) => setConfig((c) => ({ ...c, having: c.having.map((x, j) => (j === i ? { ...x, value2: Number(e.target.value) } : x)) }))} />}
              <Button variant="ghost" size="icon" aria-label="Remove group condition" onClick={() => setConfig((c) => ({ ...c, having: c.having.filter((_, j) => j !== i) }))}><Trash2 /></Button>
            </div>
          ))}
          <Button variant="outline" size="sm" className="w-fit" disabled={!summary || !config.aggregations.length}
            onClick={() => setConfig((c) => ({ ...c, having: [...c.having, { aggregate: aggKey(c.aggregations[0]), operator: "gt", value: 0 }] }))}>
            <Plus /> Add group condition
          </Button>
        </CardContent>
      </Card>

      <Card className="lg:col-span-2">
        <CardHeader>
          <CardTitle>Visualisation</CardTitle>
          <CardDescription>Charts are generated from the validated summary result. Map a grouped field to the X axis and aggregates to values.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3">
          <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Chart type">
            {CHARTS.map((c) => (
              <button key={c.v} type="button" role="radio" aria-checked={config.chart.type === c.v}
                onClick={() => setConfig((cfg) => ({ ...cfg, chart: { type: c.v, x_field: c.v === "none" ? null : cfg.chart.x_field ?? cfg.group_by[0] ?? null,
                  y_fields: c.v === "none" ? [] : cfg.chart.y_fields.length ? cfg.chart.y_fields : chartY.slice(0, 1) },
                  report_type: c.v !== "none" && cfg.group_by.length && cfg.report_type !== "SUMMARY" ? "CHART" : cfg.report_type === "CHART" && c.v === "none" ? "SUMMARY" : cfg.report_type }))}
                className={`flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-sm ${config.chart.type === c.v ? "border-primary bg-accent text-primary" : "hover:bg-slate-50"}`}>
                <c.icon className="h-4 w-4" /> {c.label}
              </button>
            ))}
          </div>
          {config.chart.type !== "none" && (
            !chartX.length ? <p className="text-sm text-amber-700">Charts need at least one grouping level (step 4).</p> : (
              <div className="grid gap-3 md:grid-cols-2">
                {config.chart.type !== "kpi" && (
                  <label className="grid gap-1 text-sm">X axis / category
                    <Select aria-label="Chart X axis" value={config.chart.x_field ?? ""} onChange={(e) => setConfig((c) => ({ ...c, chart: { ...c.chart, x_field: e.target.value } }))}>
                      {chartX.map((g) => <option key={g} value={g}>{byKey[g]?.display_name ?? g}</option>)}
                    </Select>
                  </label>
                )}
                <div className="grid gap-1 text-sm">Values
                  <div className="flex flex-wrap gap-3">
                    {chartY.map((k) => {
                      const a = config.aggregations.find((x) => aggKey(x) === k);
                      return (
                        <label key={k} className="flex items-center gap-1.5">
                          <Checkbox checked={config.chart.y_fields.includes(k)} onChange={(e) => setConfig((c) => ({ ...c, chart: { ...c.chart,
                            y_fields: e.target.checked ? [...c.chart.y_fields, k] : c.chart.y_fields.filter((y) => y !== k) } }))} />
                          {a ? aggLabel(a, byKey) : "Record count"}
                        </label>
                      );
                    })}
                  </div>
                </div>
              </div>
            )
          )}
        </CardContent>
      </Card>
    </div>
  );
}
