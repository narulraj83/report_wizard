import { useMutation } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Sparkles, Wand2 } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, CardContent, ErrorBox, Textarea } from "@/components/ui";
import { aiApi } from "@/services";
import type { AIGenerated, ReportConfig } from "@/types";
import { ConfigSummary } from "./ConfigSummary";

export const EXAMPLE_PROMPTS = [
  "Show all active employees contractor-wise",
  "Show contractors whose licences expire within 30 days",
  "Show unit-wise employee strength",
  "Show monthly attendance summary for December 2026",
  "Show employees with overtime greater than 20 hours",
  "Show pending statutory compliance by contractor",
  "Show contractors having more than five open violations",
  "Show work orders expiring within the next 60 days",
];

export function AIGeneratePanel({ onApply, initialPrompt = "", module }: {
  onApply: (config: ReportConfig, name: string, description?: string) => void; initialPrompt?: string; module?: string;
}) {
  const [prompt, setPrompt] = useState(initialPrompt);
  const gen = useMutation({ mutationFn: (p: string) => aiApi.generate(p, module) });
  const out: AIGenerated | undefined = gen.data;

  return (
    <div className="grid gap-3">
      <div className="grid gap-2">
        <Textarea
          aria-label="Describe your report"
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          placeholder="Describe the report in plain English, e.g. “Show contractors whose licences expire within 30 days”"
          onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && prompt.trim().length > 2) gen.mutate(prompt); }}
        />
        <div className="flex flex-wrap gap-1.5">
          {EXAMPLE_PROMPTS.map((p) => (
            <button key={p} type="button" onClick={() => setPrompt(p)} className="rounded-full border bg-card px-2.5 py-0.5 text-xs text-slate-600 hover:border-violet-300 hover:bg-violet-50">
              {p}
            </button>
          ))}
        </div>
        <Button variant="ai" className="w-fit" disabled={prompt.trim().length < 3} loading={gen.isPending} onClick={() => gen.mutate(prompt)}>
          {!gen.isPending && <Wand2 />} Generate report configuration
        </Button>
      </div>
      <ErrorBox error={gen.error} />
      {out && (
        <Card className="border-violet-200" data-testid="ai-result">
          <CardContent className="grid gap-3 pt-4">
            <div className="flex flex-wrap items-center gap-2">
              <Sparkles className="h-4 w-4 text-violet-600" />
              <span className="font-semibold">{out.name}</span>
              <Badge variant="ai">{out.provider === "rules" ? "Built-in AI rule engine" : out.provider}</Badge>
              {out.confidence != null && <Badge variant="secondary">confidence {Math.round(out.confidence * 100)}%</Badge>}
              {out.validation.valid ? <Badge variant="success"><CheckCircle2 className="h-3 w-3" /> validated</Badge>
                : <Badge variant="danger">validation errors</Badge>}
            </div>
            <div>
              <p className="mb-1 text-xs font-medium uppercase text-muted-foreground">How your request was interpreted</p>
              <ul className="list-disc pl-5 text-sm">{out.explanation.map((e) => <li key={e}>{e}</li>)}</ul>
            </div>
            {out.warnings.map((w) => (
              <p key={w} className="flex items-start gap-1.5 text-xs text-amber-700"><AlertTriangle className="mt-0.5 h-3.5 w-3.5" />{w}</p>
            ))}
            {!out.validation.valid && <ErrorBox error={{ message: "The generated configuration is not valid", errors: out.validation.errors }} />}
            <div className="rounded-md border bg-slate-50 p-3"><ConfigSummary config={out.config} /></div>
            <p className="text-xs text-muted-foreground">Nothing has been executed yet. Confirm to load this configuration into the wizard, where it is validated again before preview.</p>
            <div className="flex gap-2">
              <Button disabled={!out.validation.valid} onClick={() => onApply(out.config, out.name, out.description)}>
                <CheckCircle2 /> Confirm &amp; open in wizard
              </Button>
              <Button variant="outline" onClick={() => gen.reset()}>Discard</Button>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
