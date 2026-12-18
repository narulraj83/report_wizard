import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Pause, Pencil, Play, PlayCircle, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { ScheduleDialog } from "@/components/report/ScheduleDialog";
import { Badge, Button, Card, EmptyState, ErrorBox, Skeleton } from "@/components/ui";
import { schedulesApi } from "@/services";
import type { Schedule } from "@/types";
import { formatDateTime } from "@/utils/format";

export default function SchedulesPage() {
  const qc = useQueryClient();
  const [edit, setEdit] = useState<Schedule | null>(null);
  const q = useQuery({ queryKey: ["schedules"], queryFn: schedulesApi.list, refetchInterval: 15_000 });
  const refresh = () => qc.invalidateQueries({ queryKey: ["schedules"] });
  const toggle = useMutation({ mutationFn: (s: Schedule) => schedulesApi.update(s.id, { is_active: !s.is_active }), onSuccess: refresh });
  const run = useMutation({
    mutationFn: schedulesApi.runNow,
    onSuccess: (r) => { toast.success(`Schedule executed: ${r.status}`); refresh(); qc.invalidateQueries({ queryKey: ["history"] }); },
    onError: (e: Error) => toast.error(e.message),
  });
  const del = useMutation({ mutationFn: schedulesApi.remove, onSuccess: () => { toast.success("Schedule deleted"); refresh(); } });

  return (
    <div className="grid gap-4">
      <div>
        <h1 className="page-title">Scheduled Reports</h1>
        <p className="text-sm text-muted-foreground">Reports delivered automatically by email. Create schedules from a report's “Schedule” action.</p>
      </div>
      <ErrorBox error={q.error} />
      {q.isLoading ? <Skeleton className="h-40" /> : !q.data?.length ? (
        <EmptyState icon={<CalendarClock className="h-8 w-8" />} title="No scheduled reports" description="Open a report and choose Schedule to deliver it daily, weekly or monthly." />
      ) : (
        <Card className="overflow-hidden">
          <table className="w-full text-sm" data-testid="schedules-table">
            <thead className="bg-slate-50 text-left text-xs uppercase text-muted-foreground">
              <tr><th className="p-3">Schedule</th><th className="p-3">Frequency</th><th className="p-3">Format</th><th className="p-3">Recipients</th>
                <th className="p-3">Next run</th><th className="p-3">Last run</th><th className="p-3 text-right">Actions</th></tr>
            </thead>
            <tbody>
              {q.data.map((s) => (
                <tr key={s.id} className="border-t">
                  <td className="p-3">
                    <p className="font-medium">{s.name}</p>
                    <Link to={`/reports/${s.report_id}/run`} className="text-xs text-primary">{s.report_name}</Link>
                  </td>
                  <td className="p-3">{s.description}</td>
                  <td className="p-3 uppercase">{s.export_format}</td>
                  <td className="max-w-[220px] truncate p-3 text-xs text-muted-foreground" title={s.recipients.join(", ")}>{s.recipients.join(", ")}</td>
                  <td className="p-3 text-xs">{s.is_active ? formatDateTime(s.next_run_at) : <Badge variant="secondary">Paused</Badge>}</td>
                  <td className="p-3 text-xs">
                    {s.running ? <Badge variant="warning">Running</Badge> : s.last_run_at ? (
                      <span className="flex flex-col gap-0.5">{formatDateTime(s.last_run_at)}
                        {s.last_status && <Badge className="w-fit" variant={s.last_status === "SUCCESS" ? "success" : "danger"}>{s.last_status}</Badge>}</span>
                    ) : "Never"}
                  </td>
                  <td className="p-3">
                    <div className="flex justify-end gap-0.5">
                      <Button size="icon" variant="ghost" title="Run now" aria-label="Run now" loading={run.isPending && run.variables === s.id} onClick={() => run.mutate(s.id)}><PlayCircle /></Button>
                      <Button size="icon" variant="ghost" title={s.is_active ? "Pause" : "Resume"} aria-label={s.is_active ? "Pause" : "Resume"} onClick={() => toggle.mutate(s)}>{s.is_active ? <Pause /> : <Play />}</Button>
                      <Button size="icon" variant="ghost" title="Edit" aria-label="Edit" onClick={() => setEdit(s)}><Pencil /></Button>
                      <Button size="icon" variant="ghost" title="Delete" aria-label="Delete" onClick={() => confirm(`Delete schedule “${s.name}”?`) && del.mutate(s.id)}><Trash2 className="text-red-600" /></Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      {edit && <ScheduleDialog reportId={edit.report_id} reportName={edit.report_name ?? ""} schedule={edit} open onOpenChange={(v) => !v && setEdit(null)} />}
    </div>
  );
}
