import { useMutation } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, ErrorBox } from "@/components/ui";
import { aiApi } from "@/services";
import type { ReportConfig } from "@/types";

/** AI business summary derived server-side from the actual report result. */
export function AISummaryCard({ config, reportId, parameters }: { config?: ReportConfig; reportId?: number; parameters?: Record<string, unknown> }) {
  const sum = useMutation({ mutationFn: () => aiApi.summarize(reportId ? { report_id: reportId, parameters } : { config, parameters }) });
  return (
    <Card className="border-violet-200 bg-gradient-to-br from-violet-50/60 to-white">
      <CardHeader className="flex-row items-center justify-between gap-2 space-y-0">
        <CardTitle className="flex items-center gap-2"><Sparkles className="h-4 w-4 text-violet-600" /> AI report summary</CardTitle>
        <Button size="sm" variant="ai" onClick={() => sum.mutate()} loading={sum.isPending}>
          {sum.data ? "Regenerate" : "Generate summary"}
        </Button>
      </CardHeader>
      <CardContent>
        <ErrorBox error={sum.error} />
        {sum.data ? (
          <div className="space-y-2" data-testid="ai-summary">
            <p className="text-sm leading-relaxed">{sum.data.summary}</p>
            <div className="flex flex-wrap gap-1">
              {sum.data.highlights.map((h) => <Badge key={h} variant="ai">{h}</Badge>)}
              <Badge variant="outline">{sum.data.provider === "rules" ? "computed from report data" : sum.data.provider}</Badge>
            </div>
          </div>
        ) : (
          !sum.isPending && <p className="text-xs text-muted-foreground">Generates a concise business summary from the actual result rows (no invented figures).</p>
        )}
      </CardContent>
    </Card>
  );
}
