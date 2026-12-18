import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ChartConfig, ReportResult } from "@/types";
import { formatValue } from "@/utils/format";

export const PALETTE = ["#1e40af", "#0891b2", "#7c3aed", "#059669", "#d97706", "#dc2626", "#4f46e5", "#0d9488", "#be185d", "#65a30d"];

/** Charts are always drawn from the validated report result (never from client-side data). */
export function ReportChart({ result, chart, height = 320 }: { result: ReportResult; chart: ChartConfig; height?: number }) {
  if (chart.type === "none" || !chart.x_field) return null;
  const cols = Object.fromEntries(result.columns.map((c) => [c.key, c]));
  const y = chart.y_fields.filter((k) => k in cols || k === "_rows");
  if (!y.length) return <p className="text-sm text-muted-foreground">Select at least one value for the chart.</p>;
  const label = (k: string) => cols[k]?.label ?? (k === "_rows" ? "Records" : k);
  const data = result.rows.map((r) => ({
    ...r,
    __x: r[chart.x_field!] === null || r[chart.x_field!] === "" ? "(blank)" : String(r[chart.x_field!]),
  }));
  const fmt = (k: string) => (v: number) => formatValue(v, cols[k]?.data_type, cols[k]?.format);

  if (chart.type === "kpi") {
    const totals = result.grand_total ?? {};
    return (
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" data-testid="kpi-cards">
        {y.map((k, i) => (
          <div key={k} className="rounded-lg border bg-gradient-to-br from-white to-slate-50 p-4">
            <p className="text-xs uppercase text-muted-foreground">{label(k)}</p>
            <p className="mt-1 text-2xl font-semibold" style={{ color: PALETTE[i % PALETTE.length] }}>
              {fmt(k)(Number(totals[k] ?? data.reduce((s, r) => s + Number((r as Record<string, unknown>)[k] ?? 0), 0)))}
            </p>
          </div>
        ))}
      </div>
    );
  }

  return (
    <div style={{ width: "100%", height }} data-testid={`chart-${chart.type}`}>
      <ResponsiveContainer>
        {chart.type === "pie" ? (
          <PieChart>
            <Pie data={data} dataKey={y[0]} nameKey="__x" outerRadius="75%" label={(e) => e.__x}>
              {data.map((_, i) => <Cell key={i} fill={PALETTE[i % PALETTE.length]} />)}
            </Pie>
            <Tooltip formatter={(v: number) => fmt(y[0])(v)} />
            <Legend />
          </PieChart>
        ) : chart.type === "line" ? (
          <LineChart data={data} margin={{ left: 8, right: 16, top: 8 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
            <XAxis dataKey="__x" tick={{ fontSize: 11 }} />
            <YAxis tick={{ fontSize: 11 }} />
            <Tooltip formatter={(v: number, n: string) => [fmt(n)(v), label(n)]} />
            <Legend formatter={label} />
            {y.map((k, i) => <Line key={k} type="monotone" dataKey={k} stroke={PALETTE[i % PALETTE.length]} strokeWidth={2} dot={false} />)}
          </LineChart>
        ) : (
          <BarChart data={data} margin={{ left: 8, right: 16, top: 8 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
            <XAxis dataKey="__x" tick={{ fontSize: 11 }} interval={0} angle={data.length > 6 ? -25 : 0} textAnchor={data.length > 6 ? "end" : "middle"} height={data.length > 6 ? 70 : 30} />
            <YAxis tick={{ fontSize: 11 }} />
            <Tooltip formatter={(v: number, n: string) => [fmt(n)(v), label(n)]} />
            <Legend formatter={label} />
            {y.map((k, i) => <Bar key={k} dataKey={k} fill={PALETTE[i % PALETTE.length]} radius={[3, 3, 0, 0]} />)}
          </BarChart>
        )}
      </ResponsiveContainer>
    </div>
  );
}
