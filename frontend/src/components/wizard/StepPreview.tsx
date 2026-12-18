import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Copy, Save, SaveAll } from "lucide-react";
import { useMemo, useState } from "react";
import { AISummaryCard } from "@/components/ai/AISummaryCard";
import { ExportMenu } from "@/components/report/ExportMenu";
import { ReportChart } from "@/components/report/ReportChart";
import { ResultGrid } from "@/components/report/ResultGrid";
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, ErrorBox } from "@/components/ui";
import { PERM, useAuth } from "@/hooks/useAuth";
import { reportsApi } from "@/services";
import type { SortConfig } from "@/types";
import { describeFilter } from "@/utils/config";
import type { StepProps } from "./types";

export interface PreviewActions {
  onSave: () => void;
  onSaveAs: () => void;
  onDuplicate?: () => void;
  saving?: boolean;
  savedId?: number | null;
  reportName: string;
}

export function StepPreview({ config, byKey, actions }: StepProps & { actions: PreviewActions }) {
  const { has } = useAuth();
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<SortConfig[] | null>(null);
  const cfgKey = useMemo(() => JSON.stringify(config, (k, v) => (k === "_id" ? undefined : v)), [config]);

  const q = useQuery({
    queryKey: ["preview", cfgKey, page, pageSize, search, sort],
    queryFn: () => reportsApi.preview(config, { page, page_size: pageSize, search: search || null, sort_override: sort }),
    placeholderData: keepPreviousData,
    retry: false,
  });
  const groupLabels = Object.fromEntries(config.group_by.map((g) => [g, byKey[g]?.display_name ?? g]));
  const filterText = describeFilter(config.filters, byKey);

  return (
    <div className="grid gap-4">
      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 space-y-0">
          <div>
            <CardTitle>{actions.reportName || "Untitled report"} – preview</CardTitle>
            <p className="mt-1 text-xs text-muted-foreground">Filters: {filterText || "none"}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {has(PERM.EXPORT) && (
              <ExportMenu disabled={!q.data} start={(fmt) => (actions.savedId
                ? reportsApi.exportSaved(actions.savedId, fmt)
                : reportsApi.exportAdhoc(config, fmt, actions.reportName || "Ad-hoc report"))} />
            )}
            <Button variant="outline" size="sm" onClick={actions.onSaveAs} disabled={!has(PERM.CREATE)}><SaveAll /> Save as new</Button>
            {actions.onDuplicate && <Button variant="outline" size="sm" onClick={actions.onDuplicate}><Copy /> Duplicate</Button>}
            <Button size="sm" onClick={actions.onSave} loading={actions.saving} disabled={!has(PERM.CREATE)}>{!actions.saving && <Save />} Save report</Button>
          </div>
        </CardHeader>
        <CardContent>
          {q.error ? <ErrorBox error={q.error} /> : (
            <ResultGrid result={q.data} loading={q.isFetching} sort={sort} search={search} groupLabels={groupLabels}
              onSortChange={(s) => { setSort(s); setPage(1); }} onPageChange={setPage}
              onPageSizeChange={(s) => { setPageSize(s); setPage(1); }} onSearch={(s) => { setSearch(s); setPage(1); }}
              onRefresh={() => q.refetch()} />
          )}
        </CardContent>
      </Card>
      {q.data && config.chart.type !== "none" && q.data.summary_mode && (
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2">Chart <Badge variant="secondary">{config.chart.type}</Badge>
            {q.data.total_pages > 1 && <span className="text-xs font-normal text-muted-foreground">(current page)</span>}</CardTitle></CardHeader>
          <CardContent><ReportChart result={q.data} chart={config.chart} /></CardContent>
        </Card>
      )}
      {has(PERM.AI) && q.data && <AISummaryCard config={config} />}
    </div>
  );
}
