import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CalendarClock, Pencil, Play, Share2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { AISummaryCard } from "@/components/ai/AISummaryCard";
import { ExportMenu } from "@/components/report/ExportMenu";
import { ReportChart } from "@/components/report/ReportChart";
import { ResultGrid } from "@/components/report/ResultGrid";
import { ScheduleDialog } from "@/components/report/ScheduleDialog";
import { ShareDialog } from "@/components/report/ShareDialog";
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, ErrorBox, Input, Label, Spinner } from "@/components/ui";
import { PERM, useAuth } from "@/hooks/useAuth";
import { useFields } from "@/hooks/useMetadata";
import { reportsApi } from "@/services";
import type { SortConfig } from "@/types";
import { formatDateTime } from "@/utils/format";

export default function ReportViewerPage() {
  const id = Number(useParams().id);
  const nav = useNavigate();
  const qc = useQueryClient();
  const { has } = useAuth();
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<SortConfig[] | null>(null);
  const [paramDraft, setParamDraft] = useState<Record<string, string>>({});
  const [params, setParams] = useState<Record<string, string> | null>(null);
  const [shareOpen, setShareOpen] = useState(false);
  const [schedOpen, setSchedOpen] = useState(false);

  const report = useQuery({ queryKey: ["report", id], queryFn: () => reportsApi.get(id) });
  const r = report.data;
  const { byKey } = useFields(r?.module_key);

  useEffect(() => {
    if (!r) return;
    const defaults = Object.fromEntries(r.parameters.map((p) => [p.key, p.default_value ?? ""]));
    setParamDraft(defaults);
    // run immediately when no parameter needs user input
    if (r.parameters.every((p) => !p.required || p.default_value)) setParams(defaults);
  }, [r]);

  const result = useQuery({
    queryKey: ["execute", id, params, page, pageSize, search, sort],
    queryFn: () => reportsApi.execute(id, { page, page_size: pageSize, search: search || null, sort_override: sort, parameters: params ?? {} }),
    enabled: !!r && params !== null && r.permissions.can_execute,
    placeholderData: keepPreviousData,
    retry: false,
  });
  useEffect(() => { if (result.data) qc.invalidateQueries({ queryKey: ["dashboard"] }); }, [result.data, qc]);

  if (report.isLoading) return <div className="flex justify-center py-20"><Spinner /></div>;
  if (report.error || !r) return <ErrorBox error={report.error ?? { message: "Report not found" }} />;
  const groupLabels = Object.fromEntries(r.config.group_by.map((g) => [g, byKey[g]?.display_name ?? g]));

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <button onClick={() => nav(-1)} className="mb-1 flex items-center gap-1 text-xs text-muted-foreground hover:text-primary"><ArrowLeft className="h-3 w-3" /> Back</button>
          <h1 className="page-title">{r.name}</h1>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <Badge variant="outline">{r.module_name}</Badge><Badge variant="outline">{r.report_type}</Badge>
            {r.is_template && <Badge variant="secondary">Template</Badge>}
            <span>Owner: {r.owner_name}</span>
            {r.last_executed_at && <span>· Last run {formatDateTime(r.last_executed_at)}</span>}
          </div>
          {r.description && <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{r.description}</p>}
        </div>
        <div className="flex flex-wrap gap-2">
          {r.permissions.can_export && has(PERM.EXPORT) && <ExportMenu disabled={!result.data} start={(fmt) => reportsApi.exportSaved(id, fmt, params ?? {})} />}
          {r.permissions.can_edit && <Button variant="outline" size="sm" onClick={() => nav(`/wizard/${id}`)}><Pencil /> Edit</Button>}
          {!r.permissions.can_edit && has(PERM.CREATE) && <Button variant="outline" size="sm" onClick={() => nav(`/wizard?from=${id}`)}><Pencil /> Customise</Button>}
          {r.permissions.can_share && <Button variant="outline" size="sm" onClick={() => setShareOpen(true)}><Share2 /> Share</Button>}
          {r.permissions.can_schedule && <Button variant="outline" size="sm" onClick={() => setSchedOpen(true)}><CalendarClock /> Schedule</Button>}
        </div>
      </div>

      {r.parameters.length > 0 && (
        <Card>
          <CardHeader><CardTitle>Report parameters</CardTitle></CardHeader>
          <CardContent>
            <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); setPage(1); setParams({ ...paramDraft }); }}>
              {r.parameters.map((p) => (
                <div key={p.key} className="grid gap-1">
                  <Label htmlFor={`p-${p.key}`}>{p.label}{p.required && " *"}</Label>
                  <Input id={`p-${p.key}`} className="w-56" required={p.required}
                    type={p.data_type === "date" ? "date" : p.data_type === "integer" || p.data_type === "decimal" ? "number" : "text"}
                    value={paramDraft[p.key] ?? ""} onChange={(e) => setParamDraft({ ...paramDraft, [p.key]: e.target.value })} />
                </div>
              ))}
              <Button type="submit"><Play /> Run report</Button>
            </form>
          </CardContent>
        </Card>
      )}

      {!r.permissions.can_execute ? <ErrorBox error={{ message: "You do not have permission to execute this report." }} /> : (
        <Card>
          <CardContent className="pt-4">
            {params === null ? <p className="py-8 text-center text-sm text-muted-foreground">Enter the parameters above and run the report.</p>
              : result.error ? <ErrorBox error={result.error} /> : (
                <ResultGrid result={result.data} loading={result.isFetching} sort={sort} search={search} groupLabels={groupLabels}
                  onSortChange={(s) => { setSort(s); setPage(1); }} onPageChange={setPage}
                  onPageSizeChange={(s) => { setPageSize(s); setPage(1); }} onSearch={(s) => { setSearch(s); setPage(1); }}
                  onRefresh={() => result.refetch()} />
              )}
          </CardContent>
        </Card>
      )}
      {result.data && r.config.chart.type !== "none" && result.data.summary_mode && (
        <Card>
          <CardHeader><CardTitle>Chart</CardTitle></CardHeader>
          <CardContent><ReportChart result={result.data} chart={r.config.chart} /></CardContent>
        </Card>
      )}
      {has(PERM.AI) && result.data && <AISummaryCard reportId={id} parameters={params ?? {}} />}
      {shareOpen && <ShareDialog report={r} open onOpenChange={setShareOpen} />}
      {schedOpen && <ScheduleDialog reportId={id} reportName={r.name} open onOpenChange={setSchedOpen} />}
    </div>
  );
}
