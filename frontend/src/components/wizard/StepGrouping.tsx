import { ArrowDown, ArrowUp, Layers, Plus, Trash2 } from "lucide-react";
import { Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Select, Switch } from "@/components/ui";
import type { SortConfig } from "@/types";
import { aggKey, aggLabel, isSummary } from "@/utils/config";
import type { StepProps } from "./types";

function move<T>(arr: T[], i: number, d: number): T[] {
  const j = i + d;
  if (j < 0 || j >= arr.length) return arr;
  const out = [...arr];
  [out[i], out[j]] = [out[j], out[i]];
  return out;
}

export function StepGrouping({ config, setConfig, fields, byKey }: StepProps) {
  const groupable = fields.filter((f) => f.groupable);
  const summary = isSummary(config);
  // In summary reports only grouped fields and aggregates can be sorted
  const sortOptions: { key: string; label: string }[] = summary
    ? [...config.group_by.map((g) => ({ key: g, label: byKey[g]?.display_name ?? g })),
      ...config.aggregations.map((a) => ({ key: aggKey(a), label: aggLabel(a, byKey) }))]
    : fields.filter((f) => f.sortable).map((f) => ({ key: f.key, label: f.display_name }));

  const addGroup = () => {
    const next = groupable.find((f) => !config.group_by.includes(f.key));
    if (!next) return;
    setConfig((c) => ({
      ...c, group_by: [...c.group_by, next.key],
      report_type: c.report_type === "TABULAR" ? "GROUPED" : c.report_type,
      aggregations: c.aggregations.length ? c.aggregations : [{ field: "*", function: "COUNT", label: null }],
    }));
  };
  const setGroup = (i: number, key: string) => setConfig((c) => ({ ...c, group_by: c.group_by.map((g, j) => (j === i ? key : g)) }));
  const removeGroup = (i: number) => setConfig((c) => {
    const gb = c.group_by.filter((_, j) => j !== i);
    return { ...c, group_by: gb, report_type: !gb.length && c.report_type === "GROUPED" ? "TABULAR" : c.report_type };
  });
  const addSort = () => {
    const next = sortOptions.find((o) => !config.sort.some((s) => s.field === o.key));
    if (next) setConfig((c) => ({ ...c, sort: [...c.sort, { field: next.key, direction: "asc" }] }));
  };
  const setSort = (i: number, s: SortConfig) => setConfig((c) => ({ ...c, sort: c.sort.map((x, j) => (j === i ? s : x)) }));

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2"><Layers className="h-4 w-4" /> Grouping levels</CardTitle>
          <CardDescription>Group rows by up to 5 levels, e.g. Unit › Contractor › Department. Subtotals are shown at each level.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-2">
          {config.group_by.map((g, i) => (
            <div key={`${g}-${i}`} className="flex items-center gap-2" data-testid="group-level">
              <span className="w-14 text-xs font-medium text-muted-foreground">Level {i + 1}</span>
              <Select aria-label={`Group level ${i + 1}`} value={g} onChange={(e) => setGroup(i, e.target.value)}>
                {groupable.filter((f) => f.key === g || !config.group_by.includes(f.key)).map((f) => <option key={f.key} value={f.key}>{f.display_name}</option>)}
              </Select>
              <Button variant="ghost" size="icon" aria-label="Move up" disabled={i === 0} onClick={() => setConfig((c) => ({ ...c, group_by: move(c.group_by, i, -1) }))}><ArrowUp /></Button>
              <Button variant="ghost" size="icon" aria-label="Move down" disabled={i === config.group_by.length - 1} onClick={() => setConfig((c) => ({ ...c, group_by: move(c.group_by, i, 1) }))}><ArrowDown /></Button>
              <Button variant="ghost" size="icon" aria-label="Remove group level" onClick={() => removeGroup(i)}><Trash2 /></Button>
            </div>
          ))}
          {!config.group_by.length && <p className="text-sm text-muted-foreground">No grouping – rows are listed individually.</p>}
          <Button variant="outline" size="sm" className="w-fit" onClick={addGroup} disabled={config.group_by.length >= 5 || !groupable.length}><Plus /> Add group level</Button>
          <div className="mt-2 flex flex-col gap-2 border-t pt-3">
            <Switch checked={config.options.show_subtotals} onChange={(v) => setConfig((c) => ({ ...c, options: { ...c.options, show_subtotals: v } }))} label="Show group subtotals" />
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Sorting</CardTitle>
          <CardDescription>Multiple sort conditions are applied in order{config.group_by.length && !summary ? " (within groups)" : ""}.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-2">
          {config.sort.map((s, i) => (
            <div key={`${s.field}-${i}`} className="flex items-center gap-2" data-testid="sort-row">
              <span className="w-14 text-xs font-medium text-muted-foreground">{i === 0 ? "Sort by" : "then by"}</span>
              <Select aria-label={`Sort field ${i + 1}`} value={s.field} onChange={(e) => setSort(i, { ...s, field: e.target.value })}>
                {!sortOptions.some((o) => o.key === s.field) && <option value={s.field}>{byKey[s.field]?.display_name ?? s.field} (unavailable)</option>}
                {sortOptions.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}
              </Select>
              <Select aria-label={`Sort direction ${i + 1}`} className="w-36" value={s.direction} onChange={(e) => setSort(i, { ...s, direction: e.target.value as "asc" | "desc" })}>
                <option value="asc">Ascending</option><option value="desc">Descending</option>
              </Select>
              <Button variant="ghost" size="icon" aria-label="Move sort up" disabled={i === 0} onClick={() => setConfig((c) => ({ ...c, sort: move(c.sort, i, -1) }))}><ArrowUp /></Button>
              <Button variant="ghost" size="icon" aria-label="Remove sort" onClick={() => setConfig((c) => ({ ...c, sort: c.sort.filter((_, j) => j !== i) }))}><Trash2 /></Button>
            </div>
          ))}
          {!config.sort.length && <p className="text-sm text-muted-foreground">Default order.</p>}
          <Button variant="outline" size="sm" className="w-fit" onClick={addSort} disabled={!sortOptions.length || config.sort.length >= 10}><Plus /> Add sort condition</Button>
        </CardContent>
      </Card>
    </div>
  );
}
