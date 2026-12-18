import { useQuery } from "@tanstack/react-query";
import { Bot, CalendarClock, FileStack, FolderOpen, Play, Share2, Sparkles, Wand2 } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, ErrorBox, Skeleton } from "@/components/ui";
import { PERM, useAuth } from "@/hooks/useAuth";
import { aiApi, reportsApi } from "@/services";
import { formatDate, MODULE_LABEL, relativeTime } from "@/utils/format";

function Kpi({ label, value, icon: Icon, to }: { label: string; value?: number; icon: typeof FolderOpen; to: string }) {
  return (
    <Link to={to}>
      <Card className="transition-shadow hover:shadow-md">
        <CardContent className="flex items-center justify-between p-4">
          <div>
            <p className="text-xs font-medium uppercase text-muted-foreground">{label}</p>
            {value === undefined ? <Skeleton className="mt-1 h-7 w-12" /> : <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>}
          </div>
          <Icon className="h-8 w-8 text-primary/70" />
        </CardContent>
      </Card>
    </Link>
  );
}

const statusVariant = (s: string) => (s === "SUCCESS" ? "success" : s === "FAILED" ? "danger" : "warning") as "success" | "danger" | "warning";

export default function DashboardPage() {
  const { user, has } = useAuth();
  const nav = useNavigate();
  const stats = useQuery({ queryKey: ["dashboard"], queryFn: reportsApi.dashboard });
  const sugg = useQuery({ queryKey: ["suggestions"], queryFn: () => aiApi.suggestions(), enabled: has(PERM.AI) });
  const d = stats.data;

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="page-title">Welcome, {user?.full_name}</h1>
          <p className="text-sm text-muted-foreground">Contract labour reporting – build, run, schedule and analyse.</p>
        </div>
        <div className="flex gap-2">
          {has(PERM.AI) && <Button variant="ai" onClick={() => nav("/ai")}><Sparkles /> Ask AI for a report</Button>}
          {has(PERM.CREATE) && <Button onClick={() => nav("/wizard")}><Wand2 /> New report</Button>}
        </div>
      </div>
      <ErrorBox error={stats.error} />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Kpi label="Total reports" value={d?.total_reports} icon={FileStack} to="/reports/mine" />
        <Kpi label="My reports" value={d?.my_reports} icon={FolderOpen} to="/reports/mine" />
        <Kpi label="Shared with me" value={d?.shared_reports} icon={Share2} to="/reports/shared" />
        <Kpi label="Templates" value={d?.templates} icon={FileStack} to="/reports/templates" />
        <Kpi label="Scheduled" value={d?.scheduled_reports} icon={CalendarClock} to="/schedules" />
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader><CardTitle>Report executions – last 14 days</CardTitle></CardHeader>
          <CardContent className="h-64">
            {d ? (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={d.execution_trend} margin={{ left: -20, right: 10 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="date" tickFormatter={(v: string) => v.slice(5)} fontSize={11} />
                  <YAxis allowDecimals={false} fontSize={11} />
                  <Tooltip labelFormatter={(v) => formatDate(String(v))} />
                  <Line type="monotone" dataKey="count" name="Executions" stroke="#1e40af" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            ) : <Skeleton className="h-full w-full" />}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Executions by module</CardTitle></CardHeader>
          <CardContent className="h-64">
            {d ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={d.executions_by_module.map((x) => ({ ...x, label: MODULE_LABEL[x.module] ?? x.module }))} layout="vertical" margin={{ left: 30 }}>
                  <XAxis type="number" allowDecimals={false} fontSize={11} />
                  <YAxis type="category" dataKey="label" width={110} fontSize={11} />
                  <Tooltip />
                  <Bar dataKey="count" name="Executions" fill="#0891b2" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            ) : <Skeleton className="h-full w-full" />}
          </CardContent>
        </Card>
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader><CardTitle>Most used reports</CardTitle></CardHeader>
          <CardContent className="grid gap-1">
            {d?.most_used.length === 0 && <p className="text-sm text-muted-foreground">No reports executed yet.</p>}
            {d?.most_used.map((r) => (
              <Link key={r.id} to={`/reports/${r.id}/run`} className="flex items-center justify-between rounded px-2 py-1.5 text-sm hover:bg-slate-50">
                <span className="truncate">{r.name}</span><Badge variant="secondary">{r.execution_count} runs</Badge>
              </Link>
            ))}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Recent executions</CardTitle></CardHeader>
          <CardContent className="grid gap-1">
            {d?.recent_executions.slice(0, 8).map((e) => (
              <div key={e.id} className="flex items-center justify-between gap-2 px-2 py-1 text-sm">
                <span className="truncate">{e.report_name ?? "Ad-hoc report"}</span>
                <span className="flex shrink-0 items-center gap-2 text-xs text-muted-foreground">
                  {relativeTime(e.started_at)} <Badge variant={statusVariant(e.status)}>{e.status}</Badge>
                </span>
              </div>
            ))}
            <Link to="/history" className="mt-1 px-2 text-xs text-primary">View all history →</Link>
          </CardContent>
        </Card>
        <Card className="border-violet-200">
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><Bot className="h-4 w-4 text-violet-600" /> Recommended for you</CardTitle>
            <CardDescription>Based on your role, recent activity and popular reports.</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-1.5">
            {!has(PERM.AI) && <p className="text-sm text-muted-foreground">AI features are not enabled for your role.</p>}
            {sugg.data?.suggestions.slice(0, 6).map((s, i) => (
              <button key={i} type="button" className="flex items-start gap-2 rounded px-2 py-1.5 text-left text-sm hover:bg-violet-50"
                onClick={() => (s.report_id ? nav(`/reports/${s.report_id}/run`) : nav("/ai", { state: { prompt: s.prompt } }))}>
                {s.report_id ? <Play className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" /> : <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-violet-600" />}
                <span><span className="font-medium">{s.title}</span><span className="block text-xs text-muted-foreground">{s.reason}</span></span>
              </button>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
