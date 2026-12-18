import { useMutation } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, ScanSearch, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { Badge, Button, ErrorBox, Select } from "@/components/ui";
import { aiApi } from "@/services";
import type { Anomaly } from "@/types";
import { formatValue } from "@/utils/format";

const MODULES = [
  ["", "All modules"], ["employee", "Employee"], ["contractor", "Contractor"], ["contractor_licence", "Licence"],
  ["attendance", "Attendance"], ["payroll", "Payroll"], ["compliance", "Compliance"], ["violation", "Violation"],
  ["work_order", "Work Order"],
];
const SEV: Record<string, "danger" | "warning" | "secondary"> = { high: "danger", medium: "warning", low: "secondary" };

function Finding({ a }: { a: Anomaly }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="rounded-md border bg-card">
      <button type="button" className="flex w-full items-start gap-2 p-3 text-left" onClick={() => setOpen(!open)} aria-expanded={open}>
        {open ? <ChevronDown className="mt-0.5 h-4 w-4" /> : <ChevronRight className="mt-0.5 h-4 w-4" />}
        <div className="flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{a.title}</span>
            <Badge variant={SEV[a.severity]}>{a.severity}</Badge>
            <Badge variant="outline">{a.count} affected</Badge>
          </div>
          <p className="mt-0.5 text-xs text-muted-foreground">{a.reason}</p>
        </div>
      </button>
      {open && (
        <div className="overflow-x-auto border-t scroll-thin">
          <table className="w-full text-xs">
            <thead className="bg-slate-50"><tr>{a.columns.map((c) => <th key={c.key} className="px-2 py-1 text-left">{c.label}</th>)}</tr></thead>
            <tbody>
              {a.records.map((r, i) => (
                <tr key={i} className="border-t">{a.columns.map((c) => <td key={c.key} className="px-2 py-1">{formatValue(r[c.key], /date/.test(c.key) || c.key.startsWith("gap_") ? "date" : undefined)}</td>)}</tr>
              ))}
            </tbody>
          </table>
          {a.count > a.records.length && <p className="p-2 text-xs text-muted-foreground">Showing first {a.records.length} of {a.count}.</p>}
        </div>
      )}
    </div>
  );
}

export function AnomalyPanel({ defaultModule = "" }: { defaultModule?: string }) {
  const [module, setModule] = useState(defaultModule);
  const det = useMutation({ mutationFn: () => aiApi.anomalies(module || null) });
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Select aria-label="Anomaly module" className="w-48" value={module} onChange={(e) => setModule(e.target.value)}>
          {MODULES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </Select>
        <Button variant="ai" onClick={() => det.mutate()} loading={det.isPending}>{!det.isPending && <ScanSearch />} Detect anomalies</Button>
      </div>
      <ErrorBox error={det.error} />
      {det.data && (
        <div className="grid gap-2" data-testid="anomaly-results">
          <div className="flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
            <ShieldAlert className="h-4 w-4 shrink-0" />
            <div><p className="font-medium">{det.data.narrative}</p><p className="mt-1">{det.data.disclaimer}</p></div>
          </div>
          <p className="text-xs text-muted-foreground">{det.data.checks_run} checks run · {det.data.anomalies.length} finding types · {det.data.total_findings} records flagged</p>
          {det.data.anomalies.map((a) => <Finding key={a.code} a={a} />)}
        </div>
      )}
    </div>
  );
}
