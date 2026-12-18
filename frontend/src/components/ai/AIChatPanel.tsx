import { useMutation } from "@tanstack/react-query";
import { Bot, Send, Sparkles, User as UserIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Badge, Button, Input } from "@/components/ui";
import { aiApi } from "@/services";
import type { AIChatResponse, ReportConfig } from "@/types";
import { cn } from "@/utils/cn";
import { ConfigSummary } from "./ConfigSummary";

interface Msg { role: "user" | "assistant"; text: string; data?: AIChatResponse }

const STARTERS = [
  "Which fields should I select for a contractor performance report?",
  "How can I identify expired contractor licences?",
  "Add a filter for active employees",
  "Group this report by contractor",
  "Explain this report result",
];

function renderText(t: string) {
  return t.split("\n").map((line, i) => (
    <p key={i} dangerouslySetInnerHTML={{ __html: line.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/\*\*(.+?)\*\*/g, "<b>$1</b>") }} />
  ));
}

/** Conversational assistant aware of the current report configuration. */
export function AIChatPanel({ config, onApply, className }: {
  config?: ReportConfig | null; onApply?: (c: ReportConfig, name?: string) => void; className?: string;
}) {
  const [msgs, setMsgs] = useState<Msg[]>([{ role: "assistant", text: "Hi! I can suggest fields, build or modify this report, and explain results. What would you like to do?" }]);
  const [input, setInput] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const chat = useMutation({
    mutationFn: (m: string) => aiApi.chat(m, config?.module ? config : null),
    onSuccess: (data) => setMsgs((s) => [...s, { role: "assistant", text: data.reply, data }]),
    onError: (e: Error) => setMsgs((s) => [...s, { role: "assistant", text: `Sorry, that failed: ${e.message}` }]),
  });
  useEffect(() => { end.current?.scrollIntoView?.({ behavior: "smooth" }); }, [msgs]);

  const send = (m: string) => {
    if (!m.trim()) return;
    setMsgs((s) => [...s, { role: "user", text: m }]);
    setInput("");
    chat.mutate(m);
  };

  return (
    <div className={cn("flex h-full min-h-[420px] flex-col", className)}>
      <div className="flex-1 space-y-3 overflow-y-auto p-1 scroll-thin" data-testid="chat-messages">
        {msgs.map((m, i) => (
          <div key={i} className={cn("flex gap-2", m.role === "user" && "flex-row-reverse")}>
            <div className={cn("mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full", m.role === "user" ? "bg-slate-200" : "bg-violet-100 text-violet-700")}>
              {m.role === "user" ? <UserIcon className="h-4 w-4" /> : <Bot className="h-4 w-4" />}
            </div>
            <div className={cn("max-w-[85%] space-y-1 rounded-lg px-3 py-2 text-sm", m.role === "user" ? "bg-primary text-primary-foreground" : "border bg-card")}>
              {renderText(m.text)}
              {m.data?.highlights?.length ? (
                <div className="flex flex-wrap gap-1 pt-1">{m.data.highlights.map((h) => <Badge key={h} variant="ai">{h}</Badge>)}</div>
              ) : null}
              {m.data?.config && onApply && (
                <div className="mt-2 rounded border bg-slate-50 p-2 text-slate-800">
                  <ConfigSummary config={m.data.config} />
                  <Button size="sm" className="mt-2" disabled={m.data.validation ? !m.data.validation.valid : false}
                    onClick={() => onApply(m.data!.config!, m.data!.name)}>
                    <Sparkles /> Apply to wizard
                  </Button>
                </div>
              )}
            </div>
          </div>
        ))}
        {chat.isPending && <p className="pl-9 text-xs text-muted-foreground">Thinking…</p>}
        <div ref={end} />
      </div>
      <div className="flex flex-wrap gap-1 py-2">
        {STARTERS.map((s) => (
          <button key={s} type="button" onClick={() => send(s)} className="rounded-full border px-2 py-0.5 text-[11px] text-slate-600 hover:bg-violet-50">{s}</button>
        ))}
      </div>
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); send(input); }}>
        <Input aria-label="Ask the AI assistant" value={input} onChange={(e) => setInput(e.target.value)} placeholder="Ask or instruct, e.g. “sort by joining date descending”" />
        <Button type="submit" size="icon" className="h-9 w-10" aria-label="Send" disabled={!input.trim() || chat.isPending}><Send /></Button>
      </form>
    </div>
  );
}
