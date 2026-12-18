import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, ErrorBox, Select, Skeleton } from "@/components/ui";
import { reportsApi } from "@/services";
import { formatDateTime } from "@/utils/format";

const variant = (s: string) => (s === "SUCCESS" ? "success" : s === "FAILED" ? "danger" : "warning") as "success" | "danger" | "warning";

export default function HistoryPage() {
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState("");
  const [type, setType] = useState("");
  const pageSize = 25;
  const q = useQuery({
    queryKey: ["history", page, status, type],
    queryFn: () => reportsApi.history({ page, page_size: pageSize, status, execution_type: type }),
    placeholderData: keepPreviousData,
  });
  const totalPages = q.data ? Math.max(1, Math.ceil(q.data.total / pageSize)) : 1;

  return (
    <div className="grid gap-4">
      <div>
        <h1 className="page-title">Execution History</h1>
        <p className="text-sm text-muted-foreground">Audit trail of report previews, executions, exports and scheduled runs.</p>
      </div>
      <div className="flex gap-2">
        <Select className="w-44" aria-label="Status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
          <option value="">All statuses</option><option value="SUCCESS">Success</option><option value="FAILED">Failed</option><option value="RUNNING">Running</option>
        </Select>
        <Select className="w-44" aria-label="Execution type" value={type} onChange={(e) => { setType(e.target.value); setPage(1); }}>
          <option value="">All types</option><option value="PREVIEW">Preview</option><option value="EXECUTE">Execute</option>
          <option value="EXPORT">Export</option><option value="SCHEDULED">Scheduled</option>
        </Select>
      </div>
      <ErrorBox error={q.error} />
      {q.isLoading ? <Skeleton className="h-64" /> : (
        <Card className="overflow-hidden">
          <table className="w-full text-sm" data-testid="history-table">
            <thead className="bg-slate-50 text-left text-xs uppercase text-muted-foreground">
              <tr><th className="p-3">Started</th><th className="p-3">Report</th><th className="p-3">User</th><th className="p-3">Type</th>
                <th className="p-3">Status</th><th className="p-3 text-right">Rows</th><th className="p-3 text-right">Duration</th><th className="p-3">Details</th></tr>
            </thead>
            <tbody>
              {q.data?.items.map((h) => (
                <tr key={h.id} className="border-t">
                  <td className="whitespace-nowrap p-3 text-xs">{formatDateTime(h.started_at)}</td>
                  <td className="p-3">{h.report_id ? <Link className="text-primary" to={`/reports/${h.report_id}/run`}>{h.report_name}</Link> : <span className="text-muted-foreground">Ad-hoc ({h.module_key})</span>}</td>
                  <td className="p-3 text-xs">{h.user ?? "scheduler"}</td>
                  <td className="p-3"><Badge variant="outline">{h.execution_type}{h.export_format ? ` · ${h.export_format.toUpperCase()}` : ""}</Badge></td>
                  <td className="p-3"><Badge variant={variant(h.status)}>{h.status}</Badge>{h.attempt && h.attempt > 1 ? <span className="ml-1 text-xs text-muted-foreground">attempt {h.attempt}</span> : null}</td>
                  <td className="p-3 text-right tabular-nums">{h.row_count ?? "–"}</td>
                  <td className="p-3 text-right tabular-nums">{h.duration_ms != null ? `${h.duration_ms} ms` : "–"}</td>
                  <td className="max-w-[260px] truncate p-3 text-xs text-red-600" title={h.error_message ?? ""}>{h.error_message}</td>
                </tr>
              ))}
              {q.data?.items.length === 0 && <tr><td colSpan={8} className="p-6 text-center text-muted-foreground">No executions recorded.</td></tr>}
            </tbody>
          </table>
          <div className="flex items-center justify-end gap-2 border-t p-2 text-sm">
            <span className="text-muted-foreground">{q.data?.total ?? 0} records · page {page} of {totalPages}</span>
            <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
            <Button size="sm" variant="outline" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>Next</Button>
          </div>
        </Card>
      )}
    </div>
  );
}
