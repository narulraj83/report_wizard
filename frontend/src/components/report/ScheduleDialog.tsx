import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CalendarClock } from "lucide-react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";
import { Button, Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle, ErrorBox, Input, Label, Select, Switch } from "@/components/ui";
import { schedulesApi } from "@/services";
import type { Schedule } from "@/types";

const emailList = z.string().min(1, "At least one recipient is required").refine(
  (s) => s.split(/[,;\s]+/).filter(Boolean).every((e) => /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(e)),
  "Enter valid e-mail addresses separated by commas",
);

export const scheduleSchema = z.object({
  name: z.string().max(150).optional(),
  frequency: z.enum(["DAILY", "WEEKLY", "MONTHLY", "CUSTOM"]),
  time_of_day: z.string().regex(/^([01]\d|2[0-3]):[0-5]\d$/, "Use HH:MM"),
  day_of_week: z.coerce.number().min(0).max(6),
  day_of_month: z.coerce.number().min(1).max(31),
  cron_expression: z.string().optional(),
  export_format: z.enum(["xlsx", "pdf", "csv"]),
  recipients: emailList,
  is_active: z.boolean(),
  max_retries: z.coerce.number().min(0).max(5),
}).refine((v) => v.frequency !== "CUSTOM" || (v.cron_expression ?? "").trim().split(/\s+/).length === 5, {
  path: ["cron_expression"], message: "Cron needs 5 fields: minute hour day month weekday",
});

type FormValues = z.infer<typeof scheduleSchema>;
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export function ScheduleDialog({ reportId, reportName, schedule, open, onOpenChange }: {
  reportId: number; reportName: string; schedule?: Schedule | null; open: boolean; onOpenChange: (v: boolean) => void;
}) {
  const qc = useQueryClient();
  const form = useForm<FormValues>({
    resolver: zodResolver(scheduleSchema),
    values: {
      name: schedule?.name ?? "", frequency: schedule?.frequency ?? "WEEKLY", time_of_day: schedule?.time_of_day ?? "08:00",
      day_of_week: schedule?.day_of_week ?? 0, day_of_month: schedule?.day_of_month ?? 1,
      cron_expression: schedule?.cron_expression ?? "", export_format: schedule?.export_format ?? "xlsx",
      recipients: (schedule?.recipients ?? []).join(", "), is_active: schedule?.is_active ?? true,
      max_retries: schedule?.max_retries ?? 2,
    },
  });
  const freq = form.watch("frequency");
  const errors = form.formState.errors;

  const save = useMutation({
    mutationFn: (v: FormValues) => {
      const body = {
        ...v, name: v.name || undefined, recipients: v.recipients.split(/[,;\s]+/).filter(Boolean),
        cron_expression: v.frequency === "CUSTOM" ? v.cron_expression : null, parameters: schedule?.parameters ?? {},
        day_of_week: v.frequency === "WEEKLY" ? v.day_of_week : null, day_of_month: v.frequency === "MONTHLY" ? v.day_of_month : null,
      };
      return schedule ? schedulesApi.update(schedule.id, body) : schedulesApi.create(reportId, body);
    },
    onSuccess: (s) => {
      toast.success(`Scheduled: ${s.description}`);
      qc.invalidateQueries({ queryKey: ["schedules"] });
      onOpenChange(false);
    },
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader><DialogTitle className="flex items-center gap-2"><CalendarClock className="h-4 w-4" />{schedule ? "Edit schedule" : "Schedule report"} – {reportName}</DialogTitle></DialogHeader>
        <form className="grid gap-3" onSubmit={form.handleSubmit((v) => save.mutate(v))}>
          <div className="grid gap-1"><Label htmlFor="s-name">Schedule name</Label><Input id="s-name" placeholder="Optional" {...form.register("name")} /></div>
          <div className="grid grid-cols-2 gap-3">
            <div className="grid gap-1"><Label htmlFor="s-freq">Frequency</Label>
              <Select id="s-freq" {...form.register("frequency")}>
                <option value="DAILY">Daily</option><option value="WEEKLY">Weekly</option><option value="MONTHLY">Monthly</option><option value="CUSTOM">Custom (cron)</option>
              </Select></div>
            {freq !== "CUSTOM" && (
              <div className="grid gap-1"><Label htmlFor="s-time">Execution time</Label><Input id="s-time" type="time" {...form.register("time_of_day")} />
                {errors.time_of_day && <p className="text-xs text-red-600">{errors.time_of_day.message}</p>}</div>
            )}
            {freq === "WEEKLY" && (
              <div className="grid gap-1"><Label htmlFor="s-dow">Day of week</Label>
                <Select id="s-dow" {...form.register("day_of_week")}>{DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</Select></div>
            )}
            {freq === "MONTHLY" && (
              <div className="grid gap-1"><Label htmlFor="s-dom">Day of month</Label><Input id="s-dom" type="number" min={1} max={31} {...form.register("day_of_month")} />
                <span className="text-[11px] text-muted-foreground">29–31 run on the last day of the month</span></div>
            )}
            {freq === "CUSTOM" && (
              <div className="col-span-2 grid gap-1"><Label htmlFor="s-cron">Cron expression</Label>
                <Input id="s-cron" placeholder="30 6 * * mon-fri" {...form.register("cron_expression")} />
                {errors.cron_expression && <p className="text-xs text-red-600">{errors.cron_expression.message}</p>}</div>
            )}
            <div className="grid gap-1"><Label htmlFor="s-fmt">Export format</Label>
              <Select id="s-fmt" {...form.register("export_format")}><option value="xlsx">Excel</option><option value="pdf">PDF</option><option value="csv">CSV</option></Select></div>
            <div className="grid gap-1"><Label htmlFor="s-retry">Retries on failure</Label><Input id="s-retry" type="number" min={0} max={5} {...form.register("max_retries")} /></div>
          </div>
          <div className="grid gap-1"><Label htmlFor="s-to">E-mail recipients</Label>
            <Input id="s-to" placeholder="hr@company.com, compliance@company.com" {...form.register("recipients")} />
            {errors.recipients && <p className="text-xs text-red-600">{errors.recipients.message}</p>}</div>
          <Switch checked={form.watch("is_active")} onChange={(v) => form.setValue("is_active", v)} label="Active" />
          <ErrorBox error={save.error} />
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit" loading={save.isPending}>Save schedule</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
