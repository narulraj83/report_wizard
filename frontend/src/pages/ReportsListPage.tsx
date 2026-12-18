import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Copy, FileStack, Pencil, Play, Share2, Star, Trash2, Wand2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { ScheduleDialog } from "@/components/report/ScheduleDialog";
import { ShareDialog } from "@/components/report/ShareDialog";
import { Badge, Button, Card, EmptyState, ErrorBox, Input, Select, Skeleton } from "@/components/ui";
import { PERM, useAuth } from "@/hooks/useAuth";
import { useModules } from "@/hooks/useMetadata";
import { reportsApi } from "@/services";
import type { SavedReport } from "@/types";
import { relativeTime } from "@/utils/format";

const TITLES: Record<string, [string, string]> = {
  mine: ["My Reports", "Reports you own, including drafts."],
  shared: ["Shared Reports", "Reports other users have shared with you, or published to everyone."],
  templates: ["Report Templates", "Ready-made CLMS reports. Run them as-is or customise a copy."],
  favorites: ["Favourite Reports", "Reports you have starred."],
  all: ["All Reports", "Every report you can access."],
};

export default function ReportsListPage() {
  const { scope = "mine" } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const { has } = useAuth();
  const [search, setSearch] = useState("");
  const [module, setModule] = useState("");
  const [page, setPage] = useState(1);
  const [share, setShare] = useState<SavedReport | null>(null);
  const [schedule, setSchedule] = useState<SavedReport | null>(null);
  const modules = useModules();
  const pageSize = 20;

  const q = useQuery({
    queryKey: ["reports", scope, search, module, page],
    queryFn: () => reportsApi.list({ scope, search, module, page, page_size: pageSize }),
    placeholderData: keepPreviousData,
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ["reports"] });
  const fav = useMutation({ mutationFn: reportsApi.favorite, onSuccess: refresh });
  const dup = useMutation({
    mutationFn: (id: number) => reportsApi.duplicate(id),
    onSuccess: (r) => { toast.success(`Created “${r.name}”`); refresh(); nav(`/wizard/${r.id}`); },
    onError: (e: Error) => toast.error(e.message),
  });
  const del = useMutation({
    mutationFn: reportsApi.remove,
    onSuccess: () => { toast.success("Report deleted"); refresh(); },
    onError: (e: Error) => toast.error(e.message),
  });

  const [title, subtitle] = TITLES[scope] ?? TITLES.all;
  const items = q.data?.items ?? [];
  const totalPages = q.data ? Math.max(1, Math.ceil(q.data.total / pageSize)) : 1;

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><h1 className="page-title">{title}</h1><p className="text-sm text-muted-foreground">{subtitle}</p></div>
        {has(PERM.CREATE) && <Button onClick={() => nav("/wizard")}><Wand2 /> New report</Button>}
      </div>
      <div className="flex flex-wrap gap-2">
        <Input className="max-w-xs" placeholder="Search reports…" aria-label="Search reports" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
        <Select className="max-w-[220px]" aria-label="Filter by module" value={module} onChange={(e) => { setModule(e.target.value); setPage(1); }}>
          <option value="">All modules</option>
          {modules.data?.map((m) => <option key={m.key} value={m.key}>{m.name}</option>)}
        </Select>
      </div>
      <ErrorBox error={q.error} />
      {q.isLoading ? <div className="grid gap-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-16" />)}</div>
        : items.length === 0 ? (
          <EmptyState icon={<FileStack className="h-8 w-8" />} title="No reports found"
            description={scope === "mine" ? "Create one with the wizard or start from a template." : "Nothing to show here yet."}
            action={has(PERM.CREATE) && scope === "mine" ? <Button onClick={() => nav("/reports/templates")}>Browse templates</Button> : undefined} />
        ) : (
          <Card className="overflow-hidden">
            <table className="w-full text-sm" data-testid="reports-table">
              <thead className="bg-slate-50 text-left text-xs uppercase text-muted-foreground">
                <tr><th className="w-8 p-3" /><th className="p-3">Report</th><th className="p-3">Module</th><th className="p-3">Owner</th><th className="p-3">Last run</th><th className="p-3 text-right">Actions</th></tr>
              </thead>
              <tbody>
                {items.map((r) => (
                  <tr key={r.id} className="border-t hover:bg-slate-50/60">
                    <td className="p-3">
                      <button aria-label={r.is_favorite ? "Remove favourite" : "Add favourite"} onClick={() => fav.mutate(r.id)}>
                        <Star className={`h-4 w-4 ${r.is_favorite ? "fill-amber-400 text-amber-400" : "text-slate-300"}`} />
                      </button>
                    </td>
                    <td className="p-3">
                      <Link to={`/reports/${r.id}/run`} className="font-medium text-slate-900 hover:text-primary">{r.name}</Link>
                      <div className="mt-0.5 flex flex-wrap items-center gap-1">
                        {r.is_draft && <Badge variant="warning">Draft</Badge>}
                        {r.is_template && <Badge variant="secondary">Template</Badge>}
                        <Badge variant="outline">{r.report_type}</Badge>
                        {r.visibility !== "PRIVATE" && <Badge variant="outline">{r.visibility}</Badge>}
                        {r.description && <span className="line-clamp-1 text-xs text-muted-foreground">{r.description}</span>}
                      </div>
                    </td>
                    <td className="p-3 text-muted-foreground">{r.module_name}</td>
                    <td className="p-3 text-muted-foreground">{r.owner_name}</td>
                    <td className="p-3 text-muted-foreground">{r.last_executed_at ? relativeTime(r.last_executed_at) : "Never"}</td>
                    <td className="p-3">
                      <div className="flex justify-end gap-0.5">
                        {r.permissions.can_execute && <Button size="icon" variant="ghost" title="Run" aria-label="Run" onClick={() => nav(`/reports/${r.id}/run`)}><Play /></Button>}
                        {r.permissions.can_edit && <Button size="icon" variant="ghost" title="Edit" aria-label="Edit" onClick={() => nav(`/wizard/${r.id}`)}><Pencil /></Button>}
                        {!r.permissions.can_edit && has(PERM.CREATE) && <Button size="icon" variant="ghost" title="Customise" aria-label="Customise" onClick={() => nav(`/wizard?from=${r.id}`)}><Pencil /></Button>}
                        {has(PERM.CREATE) && <Button size="icon" variant="ghost" title="Duplicate" aria-label="Duplicate" onClick={() => dup.mutate(r.id)}><Copy /></Button>}
                        {r.permissions.can_share && <Button size="icon" variant="ghost" title="Share" aria-label="Share" onClick={() => setShare(r)}><Share2 /></Button>}
                        {r.permissions.can_schedule && <Button size="icon" variant="ghost" title="Schedule" aria-label="Schedule" onClick={() => setSchedule(r)}><CalendarClock /></Button>}
                        {r.permissions.can_delete && (
                          <Button size="icon" variant="ghost" title="Delete" aria-label="Delete"
                            onClick={() => confirm(`Delete report “${r.name}”?`) && del.mutate(r.id)}><Trash2 className="text-red-600" /></Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {totalPages > 1 && (
              <div className="flex items-center justify-end gap-2 border-t p-2 text-sm">
                <span className="text-muted-foreground">Page {page} of {totalPages}</span>
                <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
                <Button size="sm" variant="outline" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>Next</Button>
              </div>
            )}
          </Card>
        )}
      {share && <ShareDialog report={share} open onOpenChange={(v) => !v && setShare(null)} />}
      {schedule && <ScheduleDialog reportId={schedule.id} reportName={schedule.name} open onOpenChange={(v) => !v && setSchedule(null)} />}
    </div>
  );
}
