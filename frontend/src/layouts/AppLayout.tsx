import { Bot, CalendarClock, FileStack, FolderOpen, History, LayoutDashboard, LogOut, Settings, Share2, Wand2 } from "lucide-react";
import { NavLink, Outlet } from "react-router-dom";
import { Badge } from "@/components/ui";
import { PERM, useAuth } from "@/hooks/useAuth";
import { cn } from "@/utils/cn";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/wizard", label: "Report Wizard", icon: Wand2, perm: PERM.CREATE },
  { to: "/reports/mine", label: "My Reports", icon: FolderOpen },
  { to: "/reports/shared", label: "Shared Reports", icon: Share2 },
  { to: "/reports/templates", label: "Report Templates", icon: FileStack },
  { to: "/schedules", label: "Scheduled Reports", icon: CalendarClock },
  { to: "/history", label: "Execution History", icon: History },
  { to: "/ai", label: "AI Report Assistant", icon: Bot, perm: PERM.AI },
  { to: "/admin", label: "Administration", icon: Settings, perm: PERM.ADMIN },
];

export function AppLayout() {
  const { user, logout, has } = useAuth();
  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 flex h-screen w-60 shrink-0 flex-col bg-[hsl(var(--sidebar))] text-slate-200">
        <div className="flex items-center gap-2 px-4 py-4">
          <div className="flex h-8 w-8 items-center justify-center rounded-md bg-white/10 text-sm font-bold">CL</div>
          <div>
            <p className="text-sm font-semibold text-white">CLMS Reports</p>
            <p className="text-[11px] text-slate-400">Dynamic Report Wizard</p>
          </div>
        </div>
        <nav className="flex-1 space-y-0.5 overflow-y-auto px-2" aria-label="Main navigation">
          {NAV.filter((n) => !n.perm || has(n.perm)).map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end}
              className={({ isActive }) => cn("flex items-center gap-2.5 rounded-md px-3 py-2 text-sm transition-colors",
                isActive ? "bg-white/15 font-medium text-white" : "text-slate-300 hover:bg-white/5 hover:text-white")}>
              <n.icon className="h-4 w-4" /> {n.label}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-white/10 p-3">
          <p className="truncate text-sm font-medium text-white">{user?.full_name}</p>
          <div className="mt-1 flex items-center justify-between">
            <Badge className="bg-white/10 text-[10px] text-slate-200">{user?.role.replace("_", " ")}</Badge>
            <button onClick={logout} className="flex items-center gap-1 text-xs text-slate-400 hover:text-white"><LogOut className="h-3.5 w-3.5" /> Sign out</button>
          </div>
          <p className="mt-1 text-[11px] text-slate-500">Scope: {user?.scope_level.replace("_", " ").toLowerCase()}</p>
        </div>
      </aside>
      <main className="min-w-0 flex-1 p-6"><Outlet /></main>
    </div>
  );
}
