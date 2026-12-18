import { closestCenter, DndContext, KeyboardSensor, PointerSensor, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import { arrayMove, SortableContext, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { ChevronDown, ChevronRight, Eye, EyeOff, GripVertical, Lock, Search, X } from "lucide-react";
import { useMemo, useState } from "react";
import { Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Checkbox, Input, Label, Select } from "@/components/ui";
import type { ColumnConfig, FieldInfo } from "@/types";
import { cn } from "@/utils/cn";
import type { StepProps } from "./types";

const TYPE_BADGE: Record<string, string> = { string: "Aa", integer: "#", decimal: "#.#", date: "📅", datetime: "⏱", boolean: "✓" };

export function moveColumn(cols: ColumnConfig[], from: string, to: string): ColumnConfig[] {
  const a = cols.findIndex((c) => c.field === from);
  const b = cols.findIndex((c) => c.field === to);
  return a < 0 || b < 0 ? cols : arrayMove(cols, a, b);
}

function SelectedItem({ col, field, onChange, onRemove }: {
  col: ColumnConfig; field?: FieldInfo; onChange: (c: ColumnConfig) => void; onRemove: () => void;
}) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: col.field });
  const [open, setOpen] = useState(false);
  const visible = col.visible !== false;
  return (
    <li ref={setNodeRef} style={{ transform: CSS.Transform.toString(transform), transition }}
      className={cn("rounded-md border bg-card", isDragging && "z-10 shadow-lg ring-2 ring-primary/30", !visible && "opacity-60")}
      data-testid={`selected-${col.field}`}>
      <div className="flex items-center gap-1.5 px-2 py-1.5">
        <button type="button" className="cursor-grab touch-none text-slate-400 hover:text-slate-700" aria-label={`Drag ${field?.display_name ?? col.field}`} {...attributes} {...listeners}>
          <GripVertical className="h-4 w-4" />
        </button>
        <button type="button" onClick={() => setOpen(!open)} className="text-slate-500" aria-label="Column settings">
          {open ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
        </button>
        <span className="flex-1 truncate text-sm">
          {col.label || field?.display_name || col.field}
          {col.label && <span className="ml-1 text-[11px] text-muted-foreground">({field?.display_name})</span>}
        </span>
        <button type="button" onClick={() => onChange({ ...col, visible: !visible })} aria-label={visible ? "Hide column" : "Show column"} className="text-slate-500 hover:text-slate-800">
          {visible ? <Eye className="h-4 w-4" /> : <EyeOff className="h-4 w-4" />}
        </button>
        <button type="button" onClick={onRemove} aria-label={`Remove ${field?.display_name ?? col.field}`} className="text-slate-400 hover:text-red-600"><X className="h-4 w-4" /></button>
      </div>
      {open && (
        <div className="grid grid-cols-2 gap-2 border-t bg-slate-50 p-2">
          <div className="col-span-2 grid gap-1"><Label>Column heading</Label>
            <Input className="h-8" value={col.label ?? ""} placeholder={field?.display_name} onChange={(e) => onChange({ ...col, label: e.target.value || null })} aria-label="Column heading" /></div>
          <div className="grid gap-1"><Label>Width (px)</Label>
            <Input className="h-8" type="number" min={40} max={800} value={col.width ?? ""} placeholder={String(field?.width ?? 140)}
              onChange={(e) => onChange({ ...col, width: e.target.value ? Math.min(800, Math.max(40, Number(e.target.value))) : null })} aria-label="Column width" /></div>
          <div className="grid gap-1"><Label>Alignment</Label>
            <Select className="h-8" value={col.align ?? ""} onChange={(e) => onChange({ ...col, align: (e.target.value || null) as ColumnConfig["align"] })} aria-label="Alignment">
              <option value="">Default ({field?.align ?? "left"})</option><option value="left">Left</option><option value="center">Center</option><option value="right">Right</option>
            </Select></div>
          <div className="col-span-2 grid gap-1"><Label>Default value (shown when empty)</Label>
            <Input className="h-8" value={col.default_value ?? ""} placeholder="e.g. N/A" onChange={(e) => onChange({ ...col, default_value: e.target.value || null })} aria-label="Default value" /></div>
        </div>
      )}
    </li>
  );
}

export function StepFields({ config, setConfig, fields, byKey }: StepProps) {
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("");
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }));
  const selected = new Set(config.columns.map((c) => c.field));
  const categories = useMemo(() => [...new Set(fields.map((f) => f.category ?? "General"))], [fields]);
  const shown = fields.filter((f) => (!cat || (f.category ?? "General") === cat) &&
    (!q || f.display_name.toLowerCase().includes(q.toLowerCase()) || (f.category ?? "").toLowerCase().includes(q.toLowerCase())));
  const grouped = useMemo(() => {
    const m = new Map<string, FieldInfo[]>();
    shown.forEach((f) => m.set(f.category ?? "General", [...(m.get(f.category ?? "General") ?? []), f]));
    return [...m.entries()];
  }, [shown]);

  const toggle = (f: FieldInfo, on: boolean) => setConfig((c) => ({
    ...c, columns: on ? [...c.columns, { field: f.key, visible: true }] : c.columns.filter((x) => x.field !== f.key),
  }));
  const selectAll = () => setConfig((c) => ({
    ...c, columns: [...c.columns, ...shown.filter((f) => !selected.has(f.key)).map((f) => ({ field: f.key, visible: true }))],
  }));
  const clearAll = () => setConfig((c) => ({ ...c, columns: [] }));
  const onDragEnd = (e: DragEndEvent) => {
    if (e.over && e.active.id !== e.over.id) {
      setConfig((c) => ({ ...c, columns: moveColumn(c.columns, String(e.active.id), String(e.over!.id)) }));
    }
  };
  const isSummary = config.report_type === "SUMMARY" || config.report_type === "CHART";

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_1fr]">
      <Card>
        <CardHeader>
          <CardTitle>Available fields</CardTitle>
          <CardDescription>{fields.length} approved fields in this module{isSummary ? " – summary reports output group & aggregate columns; selected fields set their labels" : ""}.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-2">
          <div className="flex gap-2">
            <div className="relative flex-1">
              <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
              <Input className="pl-8" placeholder="Search fields…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search fields" />
            </div>
            <Select className="w-40" value={cat} onChange={(e) => setCat(e.target.value)} aria-label="Field category">
              <option value="">All categories</option>
              {categories.map((c) => <option key={c} value={c}>{c}</option>)}
            </Select>
          </div>
          <div className="flex gap-2">
            <Button size="sm" variant="outline" onClick={selectAll}>Select all</Button>
            <Button size="sm" variant="outline" onClick={clearAll} disabled={!config.columns.length}>Clear all</Button>
          </div>
          <div className="max-h-[440px] space-y-3 overflow-y-auto pr-1 scroll-thin">
            {grouped.map(([group, list]) => (
              <div key={group}>
                <p className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">{group}</p>
                <ul className="grid gap-0.5">
                  {list.map((f) => (
                    <li key={f.key}>
                      <label className="flex cursor-pointer items-center gap-2 rounded px-2 py-1 text-sm hover:bg-slate-50">
                        <Checkbox checked={selected.has(f.key)} onChange={(e) => toggle(f, e.target.checked)} aria-label={f.display_name} />
                        <span className="w-6 text-center font-mono text-[10px] text-muted-foreground">{TYPE_BADGE[f.data_type]}</span>
                        <span className="flex-1">{f.display_name}</span>
                        {f.sensitive && <Lock className="h-3 w-3 text-amber-600" aria-label="Sensitive field" />}
                        {f.groupable && <Badge variant="secondary">group</Badge>}
                        {f.aggregatable && <Badge variant="secondary">Σ</Badge>}
                      </label>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
            {!shown.length && <p className="py-6 text-center text-sm text-muted-foreground">No fields match “{q}”.</p>}
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Selected columns ({config.columns.length})</CardTitle>
          <CardDescription>Drag to reorder. Expand a column to rename it or set width, alignment and default value.</CardDescription>
        </CardHeader>
        <CardContent>
          {config.columns.length === 0 ? (
            <p className="rounded-md border border-dashed py-10 text-center text-sm text-muted-foreground">Tick fields on the left to add them to the report.</p>
          ) : (
            <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
              <SortableContext items={config.columns.map((c) => c.field)} strategy={verticalListSortingStrategy}>
                <ul className="grid max-h-[480px] gap-1.5 overflow-y-auto pr-1 scroll-thin" aria-label="Selected columns">
                  {config.columns.map((col) => (
                    <SelectedItem key={col.field} col={col} field={byKey[col.field]}
                      onChange={(nc) => setConfig((c) => ({ ...c, columns: c.columns.map((x) => (x.field === col.field ? nc : x)) }))}
                      onRemove={() => setConfig((c) => ({ ...c, columns: c.columns.filter((x) => x.field !== col.field) }))} />
                  ))}
                </ul>
              </SortableContext>
            </DndContext>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
