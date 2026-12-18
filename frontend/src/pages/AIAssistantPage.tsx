import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Bot, Lightbulb, MessagesSquare, Sparkles } from "lucide-react";
import { useLocation, useNavigate } from "react-router-dom";
import { AIChatPanel } from "@/components/ai/AIChatPanel";
import { AIGeneratePanel } from "@/components/ai/AIGeneratePanel";
import { AnomalyPanel } from "@/components/ai/AnomalyPanel";
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui";
import { aiApi } from "@/services";
import type { ReportConfig } from "@/types";

export default function AIAssistantPage() {
  const nav = useNavigate();
  const loc = useLocation();
  const initialPrompt = (loc.state as { prompt?: string } | null)?.prompt ?? "";
  const status = useQuery({ queryKey: ["ai-status"], queryFn: aiApi.status, staleTime: 60_000 });
  const sugg = useQuery({ queryKey: ["suggestions"], queryFn: () => aiApi.suggestions() });

  // Generated configs always open in the wizard for review before saving – nothing is saved or run without confirmation.
  const openInWizard = (config: ReportConfig, name?: string, description?: string) =>
    nav("/wizard", { state: { ai: { config, name, description } } });

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="page-title flex items-center gap-2"><Bot className="h-5 w-5 text-violet-600" /> AI Report Assistant</h1>
          <p className="text-sm text-muted-foreground">Describe reports in plain English. The AI only uses approved report metadata – it never writes or runs SQL.</p>
        </div>
        {status.data && (
          <Badge variant="ai">Engine: {status.data.enabled ? `${status.data.provider} · ${status.data.model}` : "built-in rule engine"}</Badge>
        )}
      </div>
      <Tabs defaultValue="generate">
        <TabsList>
          <TabsTrigger value="generate"><Sparkles className="mr-1 h-4 w-4" /> Generate report</TabsTrigger>
          <TabsTrigger value="chat"><MessagesSquare className="mr-1 h-4 w-4" /> Chat</TabsTrigger>
          <TabsTrigger value="anomalies"><AlertTriangle className="mr-1 h-4 w-4" /> Anomaly review</TabsTrigger>
          <TabsTrigger value="suggestions"><Lightbulb className="mr-1 h-4 w-4" /> Recommendations</TabsTrigger>
        </TabsList>
        <TabsContent value="generate">
          <Card>
            <CardHeader>
              <CardTitle>Natural-language report generator</CardTitle>
              <CardDescription>The proposed configuration is shown for review. Apply it to open the wizard, where you can adjust, preview and save.</CardDescription>
            </CardHeader>
            <CardContent><AIGeneratePanel initialPrompt={initialPrompt} onApply={openInWizard} /></CardContent>
          </Card>
        </TabsContent>
        <TabsContent value="chat">
          <Card>
            <CardHeader>
              <CardTitle>Conversational assistant</CardTitle>
              <CardDescription>Ask for reports, field suggestions or explanations. Generated reports open in the wizard.</CardDescription>
            </CardHeader>
            <CardContent><AIChatPanel onApply={(c, name) => openInWizard(c, name)} className="h-[520px]" /></CardContent>
          </Card>
        </TabsContent>
        <TabsContent value="anomalies"><AnomalyPanel /></TabsContent>
        <TabsContent value="suggestions">
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {sugg.data?.suggestions.map((s, i) => (
              <Card key={i} className="cursor-pointer transition-shadow hover:shadow-md"
                onClick={() => (s.report_id ? nav(`/reports/${s.report_id}/run`) : nav("/ai", { state: { prompt: s.prompt }, replace: true }))}>
                <CardContent className="p-4">
                  <Badge variant={s.type === "prompt" ? "ai" : "secondary"}>{s.type}</Badge>
                  <p className="mt-2 font-medium">{s.title}</p>
                  <p className="text-xs text-muted-foreground">{s.reason}</p>
                </CardContent>
              </Card>
            ))}
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}
