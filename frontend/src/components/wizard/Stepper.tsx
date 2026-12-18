import { Check } from "lucide-react";
import { cn } from "@/utils/cn";
import { STEPS } from "./types";

export function Stepper({ step, maxReached, onGo }: { step: number; maxReached: number; onGo: (i: number) => void }) {
  return (
    <nav aria-label="Wizard progress" className="rounded-lg border bg-card p-3">
      <ol className="flex items-center">
        {STEPS.map((s, i) => {
          const done = i < step;
          const active = i === step;
          const reachable = i <= maxReached;
          return (
            <li key={s.key} className="flex flex-1 items-center last:flex-none">
              <button
                type="button"
                disabled={!reachable}
                onClick={() => onGo(i)}
                aria-current={active ? "step" : undefined}
                className={cn("flex items-center gap-2 rounded-md px-1.5 py-1 text-left", reachable && "hover:bg-accent", !reachable && "cursor-not-allowed")}
              >
                <span className={cn(
                  "flex h-7 w-7 shrink-0 items-center justify-center rounded-full border-2 text-xs font-semibold",
                  active && "border-primary bg-primary text-white",
                  done && "border-emerald-500 bg-emerald-500 text-white",
                  !active && !done && "border-slate-300 text-slate-500",
                )}>
                  {done ? <Check className="h-4 w-4" /> : i + 1}
                </span>
                <span className="hidden flex-col md:flex">
                  <span className="text-[10px] uppercase tracking-wide text-muted-foreground">Step {i + 1}</span>
                  <span className={cn("text-xs font-medium", active ? "text-primary" : "text-slate-700")}>{s.title}</span>
                </span>
              </button>
              {i < STEPS.length - 1 && <div className={cn("mx-2 h-0.5 flex-1 rounded", i < step ? "bg-emerald-400" : "bg-slate-200")} />}
            </li>
          );
        })}
      </ol>
      <div className="mt-2 h-1 overflow-hidden rounded bg-slate-100" aria-hidden>
        <div className="h-full bg-primary transition-all" style={{ width: `${(step / (STEPS.length - 1)) * 100}%` }} />
      </div>
    </nav>
  );
}
