import { zodResolver } from "@hookform/resolvers/zod";
import { forwardRef, useEffect, useImperativeHandle } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Card, CardContent, CardDescription, CardHeader, CardTitle, Input, Label, Select, Textarea } from "@/components/ui";
import { PERM, useAuth } from "@/hooks/useAuth";
import { useCategories, useModules } from "@/hooks/useMetadata";
import type { ReportType, Visibility } from "@/types";
import type { WizardInfo } from "./types";

export const infoSchema = z.object({
  name: z.string().trim().min(3, "Report name must have at least 3 characters").max(150),
  description: z.string().max(2000).optional().default(""),
  category_id: z.coerce.number().nullable().optional(),
  module: z.string().min(1, "Select a report module"),
  report_type: z.enum(["TABULAR", "GROUPED", "SUMMARY", "CHART"]),
  visibility: z.enum(["PRIVATE", "SHARED", "PUBLIC"]),
  is_template: z.boolean().default(false),
});
export type InfoValues = z.infer<typeof infoSchema>;

export interface StepInfoHandle { validate: () => Promise<boolean> }

const TYPES: { v: ReportType; label: string; hint: string }[] = [
  { v: "TABULAR", label: "Tabular", hint: "Row-level listing" },
  { v: "GROUPED", label: "Grouped", hint: "Rows with group headers & subtotals" },
  { v: "SUMMARY", label: "Summary", hint: "Aggregated by group (pivot-style)" },
  { v: "CHART", label: "Chart", hint: "Summary visualised as chart" },
];

export const StepInfo = forwardRef<StepInfoHandle, {
  info: WizardInfo; module: string; reportType: ReportType; ownerName: string;
  onChange: (info: WizardInfo, module: string, reportType: ReportType) => void;
}>(({ info, module, reportType, ownerName, onChange }, ref) => {
  const modules = useModules();
  const categories = useCategories();
  const { has } = useAuth();
  const form = useForm<InfoValues>({
    resolver: zodResolver(infoSchema),
    defaultValues: { ...info, category_id: info.category_id ?? null, module, report_type: reportType },
    mode: "onTouched",
  });
  const errors = form.formState.errors;

  useImperativeHandle(ref, () => ({ validate: () => form.trigger() }), [form]);

  useEffect(() => {
    const sub = form.watch((v) => {
      onChange(
        { name: v.name ?? "", description: v.description ?? "", category_id: v.category_id ? Number(v.category_id) : null,
          visibility: (v.visibility ?? "PRIVATE") as Visibility, is_template: !!v.is_template },
        v.module ?? "", (v.report_type ?? "TABULAR") as ReportType,
      );
    });
    return () => sub.unsubscribe();
  }, [form, onChange]);

  // keep the form in sync when the config is replaced externally (AI apply / template load)
  useEffect(() => {
    if (form.getValues("module") !== module) form.setValue("module", module);
    if (form.getValues("report_type") !== reportType) form.setValue("report_type", reportType);
    if (form.getValues("name") !== info.name) form.setValue("name", info.name);
  }, [module, reportType, info.name, form]);

  const selectedType = form.watch("report_type");

  return (
    <Card>
      <CardHeader>
        <CardTitle>Report information</CardTitle>
        <CardDescription>Name the report and choose the CLMS module it is built on.</CardDescription>
      </CardHeader>
      <CardContent>
        <form className="grid gap-4 md:grid-cols-2" onSubmit={(e) => e.preventDefault()}>
          <div className="grid gap-1 md:col-span-2">
            <Label htmlFor="r-name">Report name *</Label>
            <Input id="r-name" placeholder="e.g. Contractor Licence Expiry – Madurai" {...form.register("name")} />
            {errors.name && <p className="text-xs text-red-600">{errors.name.message}</p>}
          </div>
          <div className="grid gap-1 md:col-span-2">
            <Label htmlFor="r-desc">Description</Label>
            <Textarea id="r-desc" placeholder="What is this report used for?" {...form.register("description")} />
          </div>
          <div className="grid gap-1">
            <Label htmlFor="r-module">Report module *</Label>
            <Select id="r-module" {...form.register("module")}>
              <option value="">Select a module…</option>
              {(modules.data ?? []).map((m) => <option key={m.key} value={m.key}>{m.name} ({m.field_count} fields)</option>)}
            </Select>
            {errors.module && <p className="text-xs text-red-600">{errors.module.message}</p>}
            {module && <p className="text-[11px] text-muted-foreground">{modules.data?.find((m) => m.key === module)?.description}</p>}
          </div>
          <div className="grid gap-1">
            <Label htmlFor="r-cat">Report category</Label>
            <Select id="r-cat" {...form.register("category_id")}>
              <option value="">Uncategorised</option>
              {(categories.data ?? []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </Select>
          </div>
          <div className="grid gap-1 md:col-span-2">
            <Label>Report type</Label>
            <div className="grid gap-2 sm:grid-cols-4" role="radiogroup" aria-label="Report type">
              {TYPES.map((t) => (
                <label key={t.v} className={`cursor-pointer rounded-md border p-2.5 text-sm transition ${selectedType === t.v ? "border-primary bg-accent" : "hover:bg-slate-50"}`}>
                  <input type="radio" className="sr-only" value={t.v} {...form.register("report_type")} />
                  <span className="font-medium">{t.label}</span>
                  <span className="block text-[11px] text-muted-foreground">{t.hint}</span>
                </label>
              ))}
            </div>
          </div>
          <div className="grid gap-1">
            <Label htmlFor="r-vis">Visibility</Label>
            <Select id="r-vis" {...form.register("visibility")}>
              <option value="PRIVATE">Private – only me</option>
              <option value="SHARED">Shared – selected users</option>
              {has(PERM.SHARE) && <option value="PUBLIC">Public – everyone in the organisation</option>}
            </Select>
          </div>
          <div className="grid gap-1">
            <Label>Report owner</Label>
            <Input value={ownerName} readOnly disabled />
          </div>
          {has(PERM.ADMIN) && (
            <label className="flex items-center gap-2 text-sm md:col-span-2">
              <input type="checkbox" {...form.register("is_template")} /> Publish as organisation template
            </label>
          )}
        </form>
      </CardContent>
    </Card>
  );
});
StepInfo.displayName = "StepInfo";
