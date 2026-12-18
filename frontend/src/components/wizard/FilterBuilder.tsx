import { useMutation } from "@tanstack/react-query";
import { Check, ChevronDown, FolderPlus, Plus, Sparkles, Trash2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Checkbox, ErrorBox, Input, Select } from "@/components/ui";
import { useLookupValues } from "@/hooks/useMetadata";
import { aiApi } from "@/services";
import type { DataType, FieldInfo, FilterCondition, FilterGroup, Operator } from "@/types";
import { cn } from "@/utils/cn";
import { DATE_TOKENS, defaultOperator, describeCondition, emptyFilterGroup, LIST_OPS, OPERATOR_LABELS, uid, VALUELESS } from "@/utils/config";
import type { StepProps } from "./types";

// ------------------------------------------------------------------ value editors
export function MultiSelect({ module, field, value, onChange }: { module: string; field: FieldInfo; value: unknown; onChange: (v: string[]) => void }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const ref = useRef<HTMLDivElement>(null);
  const selected = Array.isArray(value) ? (value as string[]) : [];
  const lookup = useLookupValues(module, field.key, open && field.lookup === "distinct");
  const options = field.lookup === "static" ? field.lookup_values ?? [] : lookup.data?.values ?? [];
  const filtered = options.filter((o) => String(o).toLowerCase().includes(q.toLowerCase()));
  useEffect(() => {
    const h = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);

  if (!field.lookup) {
    return (
      <Input aria-label="Values (comma separated)" placeholder="value1, value2" value={selected.join(", ")}
        onChange={(e) => onChange(e.target.value.split(",").map((s) => s.trim()).filter(Boolean))} />
    );
  }
  return (
    <div className="relative" ref={ref}>
      <button type="button" onClick={() => setOpen(!open)} aria-label="Select values"
        className="flex h-9 w-full items-center justify-between gap-1 rounded-md border border-input bg-card px-2 text-left text-sm">
        <span className="truncate">{selected.length ? selected.join(", ") : <span className="text-muted-foreground">Select values…</span>}</span>
        <ChevronDown className="h-4 w-4 shrink-0 opacity-60" />
      </button>
      {open && (
        <div className="absolute z-30 mt-1 w-full min-w-[220px] rounded-md border bg-card p-2 shadow-lg">
          <Input className="mb-1 h-8" placeholder="Search…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search values" />
          <div className="max-h-56 overflow-y-auto scroll-thin">
            {lookup.isLoading && <p className="p-2 text-xs text-muted-foreground">Loading…</p>}
            {filtered.map((o) => (
              <label key={String(o)} className="flex cursor-pointer items-center gap-2 rounded px-1.5 py-1 text-sm hover:bg-slate-50">
                <Checkbox checked={selected.includes(String(o))}
                  onChange={(e) => onChange(e.target.checked ? [...selected, String(o)] : selected.filter((x) => x !== String(o)))} />
                {String(o)}
              </label>
            ))}
          </div>
          {selected.length > 0 && <button type="button" className="mt-1 text-xs text-primary" onClick={() => onChange([])}>Clear selection</button>}
        </div>
      )}
    </div>
  );
}

function DateInput({ value, onChange, type, label }: { value: unknown; onChange: (v: string) => void; type: DataType; label: string }) {
  const v = typeof value === "string" ? value : "";
  const isToken = v.startsWith("@");
  return (
    <div className="flex gap-1">
      <Select aria-label={`${label} mode`} className="w-[108px] shrink-0" value={isToken ? "token" : "fixed"}
        onChange={(e) => onChange(e.target.value === "token" ? "@today" : "")}>
        <option value="fixed">Fixed date</option>
        <option value="token">Relative</option>
      </Select>
      {isToken ? (
        <Select aria-label={label} value={DATE_TOKENS.some((t) => t.value === v) ? v : "__custom"} onChange={(e) => onChange(e.target.value === "__custom" ? "@today+1" : e.target.value)}>
          {DATE_TOKENS.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
          {!DATE_TOKENS.some((t) => t.value === v) && <option value="__custom">{v}</option>}
        </Select>
      ) : (
        <Input aria-label={label} type={type === "datetime" ? "datetime-local" : "date"} value={v} onChange={(e) => onChange(e.target.value)} />
      )}
    </div>
  );
}

function SingleValue({ module, field, value, onChange, label }: { module: string; field: FieldInfo; value: unknown; onChange: (v: unknown) => void; label: string }) {
  const lookup = useLookupValues(module, field.key, field.lookup === "distinct");
  if (field.data_type === "date" || field.data_type === "datetime") {
    return <DateInput value={value} onChange={onChange} type={field.data_type} label={label} />;
  }
  if (field.data_type === "boolean") {
    return (
      <Select aria-label={label} value={value === true ? "true" : value === false ? "false" : ""} onChange={(e) => onChange(e.target.value === "true")}>
        <option value="">Select…</option><option value="true">Yes</option><option value="false">No</option>
      </Select>
    );
  }
  if (field.data_type === "integer" || field.data_type === "decimal") {
    return <Input aria-label={label} type="number" step={field.data_type === "integer" ? 1 : "any"} value={value === null || value === undefined ? "" : String(value)}
      onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))} />;
  }
  const options = field.lookup === "static" ? field.lookup_values ?? [] : lookup.data?.values ?? [];
  const listId = `dl-${field.key}`;
  return (
    <>
      <Input aria-label={label} list={options.length ? listId : undefined} value={(value as string) ?? ""} onChange={(e) => onChange(e.target.value)} placeholder="Value" />
      {options.length > 0 && <datalist id={listId}>{options.map((o) => <option key={String(o)} value={String(o)} />)}</datalist>}
    </>
  );
}

// ------------------------------------------------------------------ condition row
export function ConditionRow({ cond, fields, byKey, module, onChange, onRemove }: {
  cond: FilterCondition; fields: FieldInfo[]; byKey: Record<string, FieldInfo>; module: string;
  onChange: (c: FilterCondition) => void; onRemove: () => void;
}) {
  const field = byKey[cond.field];
  const ops: Operator[] = field?.operators ?? ["eq"];
  return (
    <div className="flex flex-wrap items-start gap-2 rounded-md border bg-card p-2" data-testid="filter-condition">
      <Select aria-label="Filter field" className="w-52" value={cond.field}
        onChange={(e) => {
          const f = byKey[e.target.value];
          onChange({ ...cond, field: e.target.value, operator: f ? defaultOperator(f.data_type) : "eq", value: null, value2: null });
        }}>
        {fields.filter((f) => f.filterable).map((f) => <option key={f.key} value={f.key}>{f.display_name}</option>)}
      </Select>
      <Select aria-label="Operator" className="w-44" value={cond.operator}
        onChange={(e) => {
          const op = e.target.value as Operator;
          const toList = LIST_OPS.includes(op), wasList = LIST_OPS.includes(cond.operator);
          onChange({ ...cond, operator: op, value: toList === wasList ? cond.value : toList ? [] : null, value2: op === "between" ? cond.value2 : null });
        }}>
        {ops.map((o) => <option key={o} value={o}>{OPERATOR_LABELS[o]}</option>)}
      </Select>
      <div className="flex min-w-[220px] flex-1 items-center gap-2">
        {field && !VALUELESS.includes(cond.operator) && (
          LIST_OPS.includes(cond.operator) ? (
            <div className="flex-1"><MultiSelect module={module} field={field} value={cond.value} onChange={(v) => onChange({ ...cond, value: v })} /></div>
          ) : (
            <>
              <div className="flex-1"><SingleValue module={module} field={field} value={cond.value} label="Value" onChange={(v) => onChange({ ...cond, value: v })} /></div>
              {cond.operator === "between" && (
                <>
                  <span className="text-xs text-muted-foreground">and</span>
                  <div className="flex-1"><SingleValue module={module} field={field} value={cond.value2} label="Second value" onChange={(v) => onChange({ ...cond, value2: v })} /></div>
                </>
              )}
            </>
          )
        )}
      </div>
      <Button variant="ghost" size="icon" onClick={onRemove} aria-label="Remove condition"><Trash2 className="text-slate-500" /></Button>
    </div>
  );
}

// ------------------------------------------------------------------ group (recursive)
export function FilterGroupEditor({ group, onChange, onRemove, depth = 0, fields, byKey, module }: {
  group: FilterGroup; onChange: (g: FilterGroup) => void; onRemove?: () => void; depth?: number;
  fields: FieldInfo[]; byKey: Record<string, FieldInfo>; module: string;
}) {
  const firstField = fields.find((f) => f.filterable);
  const addCondition = () => {
    if (!firstField) return;
    onChange({ ...group, conditions: [...group.conditions, {
      type: "condition", field: firstField.key, operator: defaultOperator(firstField.data_type), value: null, value2: null, _id: uid(),
    }] });
  };
  const addGroup = () => onChange({ ...group, conditions: [...group.conditions, emptyFilterGroup(group.logic === "AND" ? "OR" : "AND")] });
  const update = (i: number, n: FilterCondition | FilterGroup) => onChange({ ...group, conditions: group.conditions.map((x, j) => (j === i ? n : x)) });
  const remove = (i: number) => onChange({ ...group, conditions: group.conditions.filter((_, j) => j !== i) });

  return (
    <div className={cn("grid gap-2 rounded-lg border-l-4 p-3", depth === 0 ? "border-l-primary bg-slate-50/70" : depth === 1 ? "border-l-violet-400 bg-violet-50/40" : "border-l-teal-400 bg-teal-50/40")}
      data-testid={`filter-group-${depth}`}>
      <div className="flex flex-wrap items-center gap-2">
        <div className="inline-flex overflow-hidden rounded-md border bg-card" role="radiogroup" aria-label="Group logic">
          {(["AND", "OR"] as const).map((l) => (
            <button key={l} type="button" role="radio" aria-checked={group.logic === l} onClick={() => onChange({ ...group, logic: l })}
              className={cn("px-3 py-1 text-xs font-semibold", group.logic === l ? "bg-primary text-white" : "text-slate-600 hover:bg-slate-50")}>{l}</button>
          ))}
        </div>
        <span className="text-xs text-muted-foreground">{group.logic === "AND" ? "All conditions must match" : "Any condition may match"}</span>
        <div className="ml-auto flex gap-1">
          <Button size="sm" variant="outline" onClick={addCondition}><Plus /> Condition</Button>
          {depth < 4 && <Button size="sm" variant="outline" onClick={addGroup}><FolderPlus /> Group</Button>}
          {onRemove && <Button size="sm" variant="ghost" onClick={onRemove} aria-label="Remove group"><X /></Button>}
        </div>
      </div>
      {group.conditions.length === 0 && <p className="py-2 text-center text-xs text-muted-foreground">No conditions{depth === 0 ? " – all records are included" : ""}.</p>}
      {group.conditions.map((x, i) => (
        <div key={x._id ?? i} className="grid gap-1">
          {i > 0 && <span className="pl-2 text-[11px] font-bold text-primary">{group.logic}</span>}
          {x.type === "group" ? (
            <FilterGroupEditor group={x} depth={depth + 1} fields={fields} byKey={byKey} module={module}
              onChange={(g) => update(i, g)} onRemove={() => remove(i)} />
          ) : (
            <ConditionRow cond={x} fields={fields} byKey={byKey} module={module} onChange={(c) => update(i, c)} onRemove={() => remove(i)} />
          )}
        </div>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ step
export function StepFilters({ config, setConfig, fields, byKey }: StepProps) {
  const [prompt, setPrompt] = useState("");
  const parse = useMutation({ mutationFn: () => aiApi.parseFilters(config.module, prompt) });
  const proposal = parse.data?.filters;
  const withIds = (g: FilterGroup): FilterGroup => ({
    ...g, _id: uid(), conditions: g.conditions.map((x) => (x.type === "group" ? withIds(x) : { ...x, _id: uid() })),
  });
  const apply = (mode: "append" | "replace") => {
    if (!proposal) return;
    const p = withIds(proposal);
    setConfig((c) => ({
      ...c,
      filters: mode === "replace" ? p : { ...c.filters, conditions: [...c.filters.conditions, ...(p.logic === c.filters.logic ? p.conditions : [p])] },
    }));
    parse.reset();
    setPrompt("");
  };

  return (
    <div className="grid gap-4">
      <Card className="border-violet-200">
        <CardHeader>
          <CardTitle className="flex items-center gap-2"><Sparkles className="h-4 w-4 text-violet-600" /> Describe filters in plain English</CardTitle>
          <CardDescription>e.g. “employees from Trichy unit who joined after January 2026” – review the proposed conditions before applying.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-2">
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (prompt.trim().length > 1) parse.mutate(); }}>
            <Input aria-label="Describe filters" value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="Describe the records you want…" />
            <Button type="submit" variant="ai" loading={parse.isPending} disabled={prompt.trim().length < 2}>Suggest filters</Button>
          </form>
          <ErrorBox error={parse.error} />
          {proposal && (
            <div className="rounded-md border bg-violet-50/50 p-3" data-testid="ai-filter-proposal">
              {proposal.conditions.length === 0 ? <p className="text-sm text-muted-foreground">No filter conditions recognised. Try naming a field and a value.</p> : (
                <>
                  <p className="mb-1 text-xs font-medium uppercase text-muted-foreground">Proposed conditions ({proposal.logic})</p>
                  <ul className="mb-2 space-y-0.5 text-sm">
                    {proposal.conditions.map((c, i) => <li key={i}>• {c.type === "condition" ? describeCondition(c, byKey) : "(nested group)"}</li>)}
                  </ul>
                  {!parse.data!.validation.valid && <ErrorBox error={{ message: "Some conditions are invalid", errors: parse.data!.validation.errors }} />}
                  <div className="flex gap-2">
                    <Button size="sm" onClick={() => apply("append")} disabled={!parse.data!.validation.valid}><Check /> Add to filters</Button>
                    <Button size="sm" variant="outline" onClick={() => apply("replace")} disabled={!parse.data!.validation.valid}>Replace filters</Button>
                    <Button size="sm" variant="ghost" onClick={() => parse.reset()}>Discard</Button>
                  </div>
                </>
              )}
            </div>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">Filter conditions {config.filters.conditions.length > 0 && <Badge>{config.filters.conditions.length}</Badge>}</CardTitle>
          <CardDescription>Combine conditions with AND / OR and nest groups for complex logic. Relative dates (e.g. “30 days from today”) keep saved and scheduled reports current.</CardDescription>
        </CardHeader>
        <CardContent>
          <FilterGroupEditor group={config.filters} fields={fields} byKey={byKey} module={config.module} onChange={(g) => setConfig((c) => ({ ...c, filters: g }))} />
        </CardContent>
      </Card>
    </div>
  );
}
