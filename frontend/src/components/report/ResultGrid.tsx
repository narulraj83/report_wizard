import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
} from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ArrowUpDown, ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight, RefreshCw, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Badge, Button, Input, Select, Spinner } from "@/components/ui";
import type { DisplayRow, ReportResult, ResultColumn, SortConfig } from "@/types";
import { cn } from "@/utils/cn";
import { formatValue } from "@/utils/format";

type Row = Record<string, unknown>;
const helper = createColumnHelper<Row>();

interface Props {
  result?: ReportResult | null;
  loading?: boolean;
  sort?: SortConfig[] | null;
  search?: string;
  onSortChange?: (s: SortConfig[] | null) => void;
  onPageChange?: (page: number) => void;
  onPageSizeChange?: (size: number) => void;
  onSearch?: (q: string) => void;
  onRefresh?: () => void;
  groupLabels?: Record<string, string>;
  compact?: boolean;
}

const alignClass = (a?: string | null) => (a === "right" ? "text-right" : a === "center" ? "text-center" : "text-left");

export function ResultGrid({ result, loading, sort, search = "", onSortChange, onPageChange, onPageSizeChange, onSearch,
  onRefresh, groupLabels = {}, compact }: Props) {
  const [q, setQ] = useState(search);
  useEffect(() => setQ(search), [search]);
  useEffect(() => {
    if (!onSearch || q === search) return;
    const t = setTimeout(() => onSearch(q), 400);
    return () => clearTimeout(t);
  }, [q, search, onSearch]);

  const cols: ResultColumn[] = useMemo(() => result?.columns ?? [], [result]);
  const current = sort?.[0];

  const columnDefs = useMemo<ColumnDef<Row, unknown>[]>(() => cols.map((c) =>
    helper.accessor((r) => r[c.key], {
      id: c.key,
      header: () => {
        const active = current?.field === c.key;
        const Icon = !active ? ArrowUpDown : current?.direction === "asc" ? ArrowUp : ArrowDown;
        return (
          <button
            type="button"
            className={cn("inline-flex items-center gap-1 font-semibold", c.align === "right" && "flex-row-reverse")}
            onClick={() => {
              if (!onSortChange) return;
              if (!active) onSortChange([{ field: c.key, direction: "asc" }]);
              else if (current?.direction === "asc") onSortChange([{ field: c.key, direction: "desc" }]);
              else onSortChange(null);
            }}
            title="Sort"
          >
            {c.label}
            {onSortChange && <Icon className={cn("h-3 w-3", active ? "text-primary" : "text-slate-400")} />}
          </button>
        );
      },
      cell: (info) => formatValue(info.getValue(), c.data_type, c.format),
      size: c.width ?? 140,
    })), [cols, current, onSortChange]);

  const table = useReactTable({
    data: result?.rows ?? [],
    columns: columnDefs,
    getCoreRowModel: getCoreRowModel(),
    manualPagination: true,
    manualSorting: true,
    pageCount: result?.total_pages ?? 1,
  });

  const display = result?.display_rows;
  const gt = result?.grand_total;
  const cell = compact ? "px-2 py-1" : "px-3 py-1.5";

  const renderDisplay = (d: DisplayRow, i: number) => {
    if (d.kind === "header") {
      return (
        <tr key={`h${i}`} className={cn(d.level === 1 ? "bg-blue-50" : "bg-slate-50")}>
          <td colSpan={cols.length} className={cn(cell, "font-semibold text-blue-900")} style={{ paddingLeft: 12 + (d.level - 1) * 18 }}>
            {groupLabels[d.field ?? ""] ?? d.field}: {d.value === null || d.value === "" ? "(blank)" : String(d.value)}
            {d.count != null && <span className="ml-2 font-normal text-muted-foreground">({d.count} records)</span>}
            {d.continued && <span className="ml-2 text-xs font-normal italic text-muted-foreground">continued</span>}
          </td>
        </tr>
      );
    }
    if (d.kind === "subtotal") {
      const vals = d.values ?? {};
      const label = Object.values(d.group ?? {}).slice(-1)[0];
      let labelUsed = false;
      return (
        <tr key={`s${i}`} className="border-b bg-indigo-50/60 text-[13px] font-semibold italic" data-testid="subtotal-row">
          {cols.map((c, ci) => {
            if (c.key in vals) {
              return <td key={c.key} className={cn(cell, alignClass(c.align))}>{formatValue(vals[c.key], c.data_type, c.format)}</td>;
            }
            if (!labelUsed && (ci === 0 || !(cols[0].key in vals))) {
              labelUsed = true;
              return (
                <td key={c.key} className={cell}>
                  Subtotal{label !== undefined ? ` – ${label === null || label === "" ? "(blank)" : String(label)}` : ""}
                  {d.count != null && <span className="ml-1 font-normal not-italic text-muted-foreground">({d.count})</span>}
                </td>
              );
            }
            return <td key={c.key} className={cell} />;
          })}
        </tr>
      );
    }
    const r = d.row ?? {};
    return (
      <tr key={`d${i}`} className="border-b last:border-0 hover:bg-slate-50">
        {cols.map((c) => (
          <td key={c.key} className={cn(cell, alignClass(c.align))}>{formatValue(r[c.key], c.data_type, c.format)}</td>
        ))}
      </tr>
    );
  };

  return (
    <div className="flex flex-col gap-2">
      {(onSearch || onRefresh) && (
        <div className="flex flex-wrap items-center gap-2">
          {onSearch && (
            <div className="relative w-64">
              <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
              <Input aria-label="Search results" className="pl-8" placeholder="Search in results…" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
          )}
          {onRefresh && (
            <Button variant="outline" size="sm" onClick={onRefresh} loading={loading}>
              {!loading && <RefreshCw />} Refresh
            </Button>
          )}
          {result && (
            <span className="ml-auto text-xs text-muted-foreground">
              {result.total_rows.toLocaleString("en-IN")} {result.summary_mode ? "groups" : "records"} · {result.execution_ms} ms
            </span>
          )}
        </div>
      )}
      {result?.warnings?.map((w) => <Badge key={w} variant="warning" className="w-fit">{w}</Badge>)}
      <div className="relative overflow-auto rounded-md border bg-card scroll-thin" style={{ maxHeight: compact ? 360 : 560 }}>
        {loading && (
          <div className="absolute inset-0 z-10 flex items-center justify-center bg-white/60"><Spinner /></div>
        )}
        <table className="w-full border-collapse text-sm" data-testid="result-grid">
          <thead className="sticky top-0 z-[1] bg-slate-100 text-xs uppercase tracking-wide text-slate-600">
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id}>
                {hg.headers.map((h) => {
                  const c = cols.find((x) => x.key === h.id);
                  return (
                    <th key={h.id} className={cn(cell, "whitespace-nowrap border-b", alignClass(c?.align))} style={{ minWidth: Math.min(c?.width ?? 120, 320) }}>
                      {flexRender(h.column.columnDef.header, h.getContext())}
                    </th>
                  );
                })}
              </tr>
            ))}
          </thead>
          <tbody>
            {display
              ? display.map(renderDisplay)
              : table.getRowModel().rows.map((row) => (
                <tr key={row.id} className="border-b last:border-0 hover:bg-slate-50">
                  {row.getVisibleCells().map((c) => {
                    const meta = cols.find((x) => x.key === c.column.id);
                    return <td key={c.id} className={cn(cell, alignClass(meta?.align))}>{flexRender(c.column.columnDef.cell, c.getContext())}</td>;
                  })}
                </tr>
              ))}
            {result && result.rows.length === 0 && (
              <tr><td colSpan={Math.max(cols.length, 1)} className="py-10 text-center text-muted-foreground">No records match the report criteria.</td></tr>
            )}
          </tbody>
          {gt && cols.length > 0 && (
            <tfoot className="sticky bottom-0 bg-amber-50 font-semibold" data-testid="grand-total">
              <tr>
                {cols.map((c, i) => {
                  const show = c.key in gt && (c.key !== "_rows" || c.kind === "aggregate");
                  if (show) return <td key={c.key} className={cn(cell, "border-t-2 border-amber-300", alignClass(c.align))}>{formatValue(gt[c.key], c.data_type, c.format)}</td>;
                  return (
                    <td key={c.key} className={cn(cell, "border-t-2 border-amber-300")}>
                      {i === 0 ? `Grand Total (${Number(gt._rows ?? 0).toLocaleString("en-IN")} records)` : ""}
                    </td>
                  );
                })}
              </tr>
            </tfoot>
          )}
        </table>
      </div>
      {result && onPageChange && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
          <div className="flex items-center gap-2 text-muted-foreground">
            Rows per page
            <Select aria-label="Rows per page" className="h-8 w-20" value={result.page_size} onChange={(e) => onPageSizeChange?.(Number(e.target.value))}>
              {[25, 50, 100, 250, 500].map((n) => <option key={n} value={n}>{n}</option>)}
            </Select>
          </div>
          <div className="flex items-center gap-1">
            <span className="mr-2 text-muted-foreground">Page {result.page} of {result.total_pages}</span>
            <Button variant="outline" size="icon" aria-label="First page" disabled={result.page <= 1} onClick={() => onPageChange(1)}><ChevronsLeft /></Button>
            <Button variant="outline" size="icon" aria-label="Previous page" disabled={result.page <= 1} onClick={() => onPageChange(result.page - 1)}><ChevronLeft /></Button>
            <Button variant="outline" size="icon" aria-label="Next page" disabled={result.page >= result.total_pages} onClick={() => onPageChange(result.page + 1)}><ChevronRight /></Button>
            <Button variant="outline" size="icon" aria-label="Last page" disabled={result.page >= result.total_pages} onClick={() => onPageChange(result.total_pages)}><ChevronsRight /></Button>
          </div>
        </div>
      )}
    </div>
  );
}
