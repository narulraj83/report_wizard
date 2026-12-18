import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Bot, FileDown, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { AIChatPanel } from "@/components/ai/AIChatPanel";
import { Button, Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle, ErrorBox, Input, Label, Spinner } from "@/components/ui";
import { StepFilters } from "@/components/wizard/FilterBuilder";
import { StepAggregation } from "@/components/wizard/StepAggregation";
import { StepFields } from "@/components/wizard/StepFields";
import { StepGrouping } from "@/components/wizard/StepGrouping";
import { StepInfo, type StepInfoHandle } from "@/components/wizard/StepInfo";
import { StepPreview } from "@/components/wizard/StepPreview";
import { Stepper } from "@/components/wizard/Stepper";
import { STEPS, type WizardInfo } from "@/components/wizard/types";
import { PERM, useAuth } from "@/hooks/useAuth";
import { useFields } from "@/hooks/useMetadata";
import { reportsApi } from "@/services";
import type { ReportConfig, ReportType, ValidationIssue } from "@/types";
import { emptyConfig, isSummary, normalizeConfig, pruneConfig } from "@/utils/config";

interface AIState { config: ReportConfig; name?: string; description?: string }

const blankInfo: WizardInfo = { name: "", description: "", category_id: null, visibility: "PRIVATE", is_template: false };

export default function ReportWizardPage() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { user, has } = useAuth();
  const fromId = params.get("from");
  const loadId = id ? Number(id) : fromId ? Number(fromId) : null;

  const [step, setStep] = useState(0);
  const [maxReached, setMaxReached] = useState(0);
  const [info, setInfo] = useState<WizardInfo>(blankInfo);
  const [config, setConfigState] = useState<ReportConfig>(emptyConfig());
  const [savedId, setSavedId] = useState<number | null>(id ? Number(id) : null);
  const [canEdit, setCanEdit] = useState(true);
  const [dirty, setDirty] = useState(false);
  const [needsDefaults, setNeedsDefaults] = useState(false);
  const [stepErrors, setStepErrors] = useState<ValidationIssue[] | null>(null);
  const [assistant, setAssistant] = useState(false);
  const [saveAsOpen, setSaveAsOpen] = useState(false);
  const [saveAsName, setSaveAsName] = useState("");
  const infoRef = useRef<StepInfoHandle>(null);
  const loadedRef = useRef(false);

  const setConfig = useCallback((u: (c: ReportConfig) => ReportConfig) => { setConfigState(u); setDirty(true); }, []);
  const { fields, byKey, isLoading: fieldsLoading } = useFields(config.module || null);

  const existing = useQuery({ queryKey: ["report", loadId], queryFn: () => reportsApi.get(loadId!), enabled: !!loadId });

  // ---- initial load: saved report, template ("?from="), or AI-generated config (router state)
  useEffect(() => {
    if (loadedRef.current) return;
    const ai = (location.state as { ai?: AIState } | null)?.ai;
    if (ai) {
      loadedRef.current = true;
      setConfigState(normalizeConfig(ai.config));
      setInfo({ ...blankInfo, name: ai.name ?? "", description: ai.description ?? "" });
      setStep(5);
      setMaxReached(5);
      setDirty(true);
      return;
    }
    if (existing.data) {
      loadedRef.current = true;
      const r = existing.data;
      setConfigState(normalizeConfig(r.config));
      if (id) {
        setInfo({ name: r.name, description: r.description ?? "", category_id: r.category_id ?? null, visibility: r.visibility, is_template: r.is_template });
        setCanEdit(r.permissions.can_edit);
      } else {
        setInfo({ ...blankInfo, name: `${r.name} (custom)`, description: r.description ?? "", category_id: r.category_id ?? null });
      }
      setMaxReached(5);
    }
  }, [existing.data, id, location.state]);

  // ---- default columns when a module is chosen for a fresh report
  useEffect(() => {
    if (needsDefaults && fields.length && config.columns.length === 0) {
      setConfigState((c) => ({ ...c, columns: fields.filter((f) => f.is_default && !f.sensitive).map((f) => ({ field: f.key, visible: true })) }));
      setNeedsDefaults(false);
    }
  }, [needsDefaults, fields, config.columns.length]);

  // drop references to fields that are not available to this user (e.g. sensitive fields on a shared report)
  useEffect(() => {
    if (fields.length && config.module) setConfigState((c) => pruneConfig(c, byKey));
  }, [fields.length, byKey, config.module]);

  const onInfoChange = useCallback((i: WizardInfo, module: string, reportType: ReportType) => {
    setInfo(i);
    setDirty(true);
    setConfigState((c) => {
      if (module !== c.module) {
        setNeedsDefaults(!!module);
        return { ...emptyConfig(module), report_type: reportType };
      }
      if (reportType !== c.report_type) {
        const aggs = (reportType === "SUMMARY" || reportType === "CHART") && !c.aggregations.length
          ? [{ field: "*", function: "COUNT" as const, label: null }] : c.aggregations;
        return { ...c, report_type: reportType, aggregations: aggs };
      }
      return c;
    });
  }, []);

  // ---- persistence
  const body = (draft: boolean, name = info.name) => ({
    name: name.trim(), description: info.description || null, category_id: info.category_id, visibility: info.visibility,
    is_template: info.is_template, is_draft: draft, config,
  });
  const afterSave = (rid: number, msg: string) => {
    toast.success(msg);
    setDirty(false);
    qc.invalidateQueries({ queryKey: ["reports"] });
    qc.invalidateQueries({ queryKey: ["report", rid] });
    if (savedId !== rid) {
      setSavedId(rid);
      navigate(`/wizard/${rid}`, { replace: true });
    }
  };
  const save = useMutation({
    mutationFn: ({ draft }: { draft: boolean }) => (savedId && canEdit ? reportsApi.update(savedId, body(draft)) : reportsApi.create(body(draft))),
    onSuccess: (r, v) => afterSave(r.id, v.draft ? "Draft saved" : `Report “${r.name}” saved`),
    onError: (e: Error & { errors?: ValidationIssue[] }) => { setStepErrors(e.errors?.length ? e.errors : null); toast.error(e.message); },
  });
  const saveAs = useMutation({
    mutationFn: () => reportsApi.create({ ...body(false, saveAsName), is_template: false }),
    onSuccess: (r) => { setSaveAsOpen(false); setCanEdit(true); setSavedId(null); afterSave(r.id, `Saved as “${r.name}”`); navigate(`/wizard/${r.id}`, { replace: true }); },
  });
  const duplicate = useMutation({
    mutationFn: () => reportsApi.duplicate(savedId!),
    onSuccess: (r) => { toast.success(`Duplicated as “${r.name}”`); qc.invalidateQueries({ queryKey: ["reports"] }); navigate(`/wizard/${r.id}`); loadedRef.current = false; },
  });

  // ---- navigation
  const visibleCols = config.columns.filter((c) => c.visible !== false).length;
  const go = async (target: number) => {
    setStepErrors(null);
    if (target > step) {
      if (step === 0 && !(await infoRef.current?.validate())) return;
      if (target >= 2 && !config.module) { toast.error("Select a report module first"); setStep(0); return; }
      if (target >= 2 && !isSummary(config) && visibleCols === 0) {
        setStepErrors([{ path: "columns", message: "Select at least one visible column" }]);
        setStep(1);
        return;
      }
      if (target === 5) {
        const v = await reportsApi.validate(config).catch((e) => ({ valid: false, errors: e.errors ?? [{ path: "", message: e.message }], warnings: [] }));
        if (!v.valid) { setStepErrors(v.errors); return; }
      }
    }
    setStep(target);
    setMaxReached((m) => Math.max(m, target));
  };

  const applyAI = (c: ReportConfig, name?: string) => {
    const nc = normalizeConfig(c);
    setConfigState(nc);
    setDirty(true);
    if (!info.name && name) setInfo((i) => ({ ...i, name }));
    toast.success("AI configuration applied – review it in the wizard");
    setMaxReached(5);
  };

  if (loadId && existing.isLoading) return <div className="flex justify-center py-20"><Spinner /></div>;
  if (existing.error) return <ErrorBox error={existing.error} />;

  const stepProps = { config, setConfig, fields, byKey };
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="page-title">{savedId ? `Edit report: ${info.name}` : "Dynamic Report Wizard"}</h1>
          <p className="text-sm text-muted-foreground">Build a report step by step – no SQL required.{!canEdit && " You can view this report but changes must be saved as a new report."}</p>
        </div>
        <div className="flex gap-2">
          {has(PERM.AI) && <Button variant="ai" onClick={() => setAssistant(!assistant)}><Bot /> AI assistant</Button>}
        </div>
      </div>
      <Stepper step={step} maxReached={maxReached} onGo={go} />
      <div className={assistant ? "grid gap-4 xl:grid-cols-[1fr_380px]" : ""}>
        <div className="grid min-w-0 gap-4">
          {stepErrors && <ErrorBox error={{ message: "Please fix the following before continuing", errors: stepErrors }} />}
          {step > 0 && config.module && fieldsLoading && <div className="flex justify-center py-10"><Spinner /></div>}
          <div hidden={step !== 0}>
            <StepInfo ref={infoRef} info={info} module={config.module} reportType={config.report_type} ownerName={user?.full_name ?? ""} onChange={onInfoChange} />
          </div>
          {step === 1 && <StepFields {...stepProps} />}
          {step === 2 && <StepFilters {...stepProps} />}
          {step === 3 && <StepGrouping {...stepProps} />}
          {step === 4 && <StepAggregation {...stepProps} />}
          {step === 5 && (
            <StepPreview {...stepProps} actions={{
              reportName: info.name, savedId: canEdit ? savedId : null, saving: save.isPending,
              onSave: () => (canEdit ? save.mutate({ draft: false }) : (setSaveAsName(`${info.name} (copy)`), setSaveAsOpen(true))),
              onSaveAs: () => { setSaveAsName(savedId ? `${info.name} (copy)` : info.name); setSaveAsOpen(true); },
              onDuplicate: savedId ? () => duplicate.mutate() : undefined,
            }} />
          )}
          <div className="sticky bottom-0 z-10 -mx-1 flex flex-wrap items-center gap-2 rounded-lg border bg-card/95 p-3 shadow-sm backdrop-blur">
            <Button variant="outline" onClick={() => { if (!dirty || confirm("Discard unsaved changes?")) navigate("/reports/mine"); }}><X /> Cancel</Button>
            {has(PERM.CREATE) && canEdit && (
              <Button variant="secondary" onClick={() => { if (info.name.trim().length < 3 || !config.module) { toast.error("Enter a report name and module first"); setStep(0); return; } save.mutate({ draft: true }); }} loading={save.isPending}>
                <FileDown /> Save draft
              </Button>
            )}
            <span className="ml-auto text-xs text-muted-foreground">Step {step + 1} of {STEPS.length}: {STEPS[step].title}{dirty && " · unsaved changes"}</span>
            <Button variant="outline" disabled={step === 0} onClick={() => go(step - 1)}><ArrowLeft /> Back</Button>
            {step < STEPS.length - 1 && <Button onClick={() => go(step + 1)}>Next <ArrowRight /></Button>}
          </div>
        </div>
        {assistant && (
          <aside className="h-fit rounded-lg border bg-card p-3 xl:sticky xl:top-4" aria-label="AI assistant">
            <div className="mb-2 flex items-center justify-between">
              <p className="flex items-center gap-2 text-sm font-semibold"><Bot className="h-4 w-4 text-violet-600" /> AI report assistant</p>
              <Button variant="ghost" size="icon" aria-label="Close assistant" onClick={() => setAssistant(false)}><X /></Button>
            </div>
            <AIChatPanel config={config.module ? config : null} onApply={applyAI} className="h-[560px]" />
          </aside>
        )}
      </div>
      <Dialog open={saveAsOpen} onOpenChange={setSaveAsOpen}>
        <DialogContent>
          <DialogHeader><DialogTitle>Save as new report</DialogTitle></DialogHeader>
          <div className="grid gap-1"><Label htmlFor="saveas">Report name</Label><Input id="saveas" value={saveAsName} onChange={(e) => setSaveAsName(e.target.value)} /></div>
          <ErrorBox error={saveAs.error} />
          <DialogFooter>
            <Button variant="outline" onClick={() => setSaveAsOpen(false)}>Cancel</Button>
            <Button disabled={saveAsName.trim().length < 3} loading={saveAs.isPending} onClick={() => saveAs.mutate()}>Save</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
