// Mirrors backend/app/schemas/report_config.py and API responses.

export type DataType = "string" | "integer" | "decimal" | "date" | "datetime" | "boolean";
export type Operator =
  | "eq" | "neq" | "contains" | "not_contains" | "starts_with" | "ends_with"
  | "gt" | "lt" | "gte" | "lte" | "between" | "in" | "not_in" | "is_empty" | "is_not_empty";
export type AggFunction = "COUNT" | "COUNT_DISTINCT" | "SUM" | "AVG" | "MIN" | "MAX";
export type ReportType = "TABULAR" | "GROUPED" | "SUMMARY" | "CHART";
export type Visibility = "PRIVATE" | "SHARED" | "PUBLIC";

export interface ColumnConfig {
  field: string;
  label?: string | null;
  width?: number | null;
  align?: "left" | "center" | "right" | null;
  visible?: boolean;
  default_value?: string | null;
}

export interface FilterCondition {
  type: "condition";
  field: string;
  operator: Operator;
  value?: unknown;
  value2?: unknown;
  _id?: string; // client-side key (stripped before sending)
}

export interface FilterGroup {
  type: "group";
  logic: "AND" | "OR";
  conditions: (FilterCondition | FilterGroup)[];
  _id?: string;
}

export interface SortConfig { field: string; direction: "asc" | "desc" }
export interface AggregationConfig { field: string; function: AggFunction; label?: string | null }
export interface HavingCondition {
  aggregate: string;
  operator: "eq" | "neq" | "gt" | "lt" | "gte" | "lte" | "between";
  value: number;
  value2?: number | null;
}
export interface ChartConfig { type: "none" | "bar" | "line" | "pie" | "kpi"; x_field?: string | null; y_fields: string[] }

export interface ReportConfig {
  module: string;
  report_type: ReportType;
  columns: ColumnConfig[];
  filters: FilterGroup;
  group_by: string[];
  sort: SortConfig[];
  aggregations: AggregationConfig[];
  having: HavingCondition[];
  options: { show_subtotals: boolean; show_grand_total: boolean };
  chart: ChartConfig;
}

export interface ModuleInfo { id: number; key: string; name: string; description?: string; icon?: string; field_count: number }

export interface FieldInfo {
  id: number;
  key: string;
  display_name: string;
  category?: string | null;
  data_type: DataType;
  filterable: boolean;
  sortable: boolean;
  groupable: boolean;
  aggregatable: boolean;
  sensitive: boolean;
  is_default: boolean;
  format?: string | null;
  width?: number | null;
  align?: "left" | "center" | "right" | null;
  operators: Operator[];
  aggregations: AggFunction[];
  description?: string | null;
  lookup?: "static" | "distinct" | null;
  lookup_values?: string[] | null;
}

export interface ResultColumn {
  key: string;
  label: string;
  data_type: DataType;
  kind: "field" | "aggregate";
  format?: string | null;
  align?: string | null;
  width?: number | null;
}

export interface DisplayRow {
  kind: "header" | "data" | "subtotal";
  level: number;
  field?: string | null;
  value?: unknown;
  continued?: boolean;
  row?: Record<string, unknown> | null;
  group?: Record<string, unknown> | null;
  values?: Record<string, unknown> | null;
  count?: number | null;
}

export interface ReportResult {
  columns: ResultColumn[];
  rows: Record<string, unknown>[];
  display_rows: DisplayRow[] | null;
  total_rows: number;
  page: number;
  page_size: number;
  total_pages: number;
  summary_mode: boolean;
  grand_total: Record<string, unknown> | null;
  applied_filters: string[];
  warnings: string[];
  execution_ms: number;
}

export interface ValidationIssue { path: string; message: string }
export interface ValidationResult { valid: boolean; errors: ValidationIssue[]; warnings: string[] }

export interface ReportPermissions {
  can_view: boolean; can_edit: boolean; can_execute: boolean; can_export: boolean;
  can_schedule: boolean; can_share: boolean; can_delete: boolean;
}

export interface ShareEntry {
  user_id: number; full_name?: string; can_view?: boolean; can_edit: boolean; can_execute: boolean;
  can_export: boolean; can_schedule: boolean;
}

export interface SavedReport {
  id: number;
  name: string;
  description?: string | null;
  category_id?: number | null;
  category_name?: string | null;
  module_key: string;
  module_name: string;
  report_type: ReportType;
  visibility: Visibility;
  owner_id: number;
  owner_name?: string | null;
  config: ReportConfig;
  is_template: boolean;
  is_draft: boolean;
  version: number;
  execution_count: number;
  last_executed_at?: string | null;
  created_at: string;
  modified_at: string;
  is_favorite: boolean;
  permissions: ReportPermissions;
  parameters: { key: string; label: string; data_type: DataType; default_value?: string | null; required: boolean }[];
  shares?: ShareEntry[];
}

export interface Paged<T> { items: T[]; total: number; page: number; page_size: number }

export interface User {
  id: number; username: string; full_name: string; email?: string | null; role: string;
  scope_level: string; scope_ids: number[]; permissions: string[]; is_active?: boolean;
}

export interface Category { id: number; code: string; name: string; description?: string }

export interface ExportJob {
  id: string; status: "PENDING" | "RUNNING" | "COMPLETED" | "FAILED"; export_format: string;
  file_name?: string | null; row_count?: number | null; error_message?: string | null;
  created_at?: string; completed_at?: string | null; download_url?: string | null;
}

export interface Schedule {
  id: number; report_id: number; report_name?: string; name: string;
  frequency: "DAILY" | "WEEKLY" | "MONTHLY" | "CUSTOM"; time_of_day: string;
  day_of_week?: number | null; day_of_month?: number | null; cron_expression?: string | null;
  export_format: "xlsx" | "pdf" | "csv"; recipients: string[]; parameters: Record<string, unknown>;
  is_active: boolean; next_run_at?: string | null; last_run_at?: string | null; last_status?: string | null;
  retry_count: number; max_retries: number; description: string; running: boolean;
}

export interface ExecutionLog {
  id: number; report_id?: number | null; report_name?: string | null; module_key?: string | null; user?: string | null;
  execution_type: string; status: string; row_count?: number | null; duration_ms?: number | null;
  export_format?: string | null; error_message?: string | null; started_at: string; finished_at?: string | null;
  attempt?: number;
}

export interface AIGenerated {
  provider: string; name: string; description?: string; config: ReportConfig; explanation: string[];
  confidence?: number | null; warnings: string[]; validation: { valid: boolean; errors: ValidationIssue[] };
  requires_confirmation: boolean;
}

export interface AIChatResponse {
  action: "answer" | "generate" | "modify"; reply: string; config?: ReportConfig; provider?: string;
  explanation?: string[]; changes?: string[]; validation?: { valid: boolean; errors: ValidationIssue[] };
  highlights?: string[]; name?: string;
}

export interface AISummary { summary: string; highlights: string[]; facts: Record<string, unknown>; provider: string }

export interface Anomaly {
  code: string; title: string; module: string; severity: "high" | "medium" | "low"; reason: string; count: number;
  columns: { key: string; label: string }[]; records: Record<string, unknown>[];
}
export interface AnomalyResult {
  generated_at: string; module?: string | null; checks_run: number; disclaimer: string; anomalies: Anomaly[];
  total_findings: number; narrative: string; provider: string;
}

export interface Suggestion {
  type: "recent" | "popular" | "template" | "prompt"; title: string; reason: string; module: string;
  report_id?: number; prompt?: string;
}

export interface DashboardStats {
  total_reports: number; my_reports: number; shared_reports: number; templates: number; scheduled_reports: number;
  recent_executions: { id: number; report_id?: number; report_name?: string; execution_type: string; status: string;
    row_count?: number; duration_ms?: number; started_at: string }[];
  most_used: { id: number; name: string; execution_count: number; last_executed_at?: string }[];
  execution_trend: { date: string; count: number }[];
  executions_by_module: { module: string; count: number }[];
}
