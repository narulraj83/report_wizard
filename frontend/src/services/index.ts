import type {
  AIChatResponse,
  AIGenerated,
  AISummary,
  AnomalyResult,
  Category,
  DashboardStats,
  ExecutionLog,
  ExportJob,
  FieldInfo,
  FilterGroup,
  ModuleInfo,
  Paged,
  ReportConfig,
  ReportResult,
  SavedReport,
  Schedule,
  ShareEntry,
  SortConfig,
  Suggestion,
  User,
  ValidationResult,
  Visibility,
} from "@/types";
import { api, downloadFile, request, tokenStore } from "./api";

export interface LoginResponse { access_token: string; expires_in: number; user: User }

export const authApi = {
  login: async (username: string, password: string) => {
    const r = await request<LoginResponse>("/api/v1/auth/login", { method: "POST", json: { username, password } });
    tokenStore.set(r.access_token);
    return r;
  },
  me: () => api.get<User>("/api/v1/auth/me"),
  users: () => api.get<{ id: number; username: string; full_name: string; role: string }[]>("/api/v1/auth/users"),
  logout: () => tokenStore.clear(),
};

export const metadataApi = {
  modules: () => api.get<ModuleInfo[]>("/api/v1/metadata/modules"),
  fields: (module: string) => api.get<{ module: ModuleInfo; fields: FieldInfo[] }>(`/api/v1/metadata/fields/${module}`),
  joins: (module: string) => api.get<{ module: string; joins: { alias: string; entity: string; join_type: string }[] }>(
    `/api/v1/metadata/joins/${module}`),
  values: (module: string, field: string, search?: string) =>
    api.get<{ values: string[] }>(
      `/api/v1/metadata/fields/${module}/${field}/values${search ? `?search=${encodeURIComponent(search)}` : ""}`),
  categories: () => api.get<Category[]>("/api/v1/metadata/categories"),
  operators: () => api.get<{ operators: Record<string, string>; date_tokens: Record<string, string>;
    aggregations: Record<string, string> }>("/api/v1/metadata/operators"),
};

export interface RunParams {
  page?: number; page_size?: number; search?: string | null; sort_override?: SortConfig[] | null;
  parameters?: Record<string, unknown>;
}

export interface ReportSaveBody {
  name: string; description?: string | null; category_id?: number | null; visibility: Visibility;
  is_template?: boolean; is_draft?: boolean; config: ReportConfig;
}

export const reportsApi = {
  list: (q: { scope?: string; search?: string; module?: string; page?: number; page_size?: number } = {}) => {
    const p = new URLSearchParams();
    Object.entries(q).forEach(([k, v]) => v !== undefined && v !== "" && p.set(k, String(v)));
    return api.get<Paged<SavedReport>>(`/api/v1/reports?${p.toString()}`);
  },
  get: (id: number) => api.get<SavedReport>(`/api/v1/reports/${id}`),
  create: (body: ReportSaveBody) => api.post<SavedReport>("/api/v1/reports", body),
  update: (id: number, body: Partial<ReportSaveBody>) => api.put<SavedReport>(`/api/v1/reports/${id}`, body),
  remove: (id: number) => api.del<void>(`/api/v1/reports/${id}`),
  duplicate: (id: number, name?: string) => api.post<SavedReport>(`/api/v1/reports/${id}/duplicate`, { name }),
  favorite: (id: number) => api.post<{ is_favorite: boolean }>(`/api/v1/reports/${id}/favorite`),
  share: (id: number, shares: ShareEntry[], visibility?: Visibility) =>
    api.put<SavedReport>(`/api/v1/reports/${id}/share`, { shares, visibility }),
  validate: (config: ReportConfig, parameters: Record<string, unknown> = {}) =>
    api.post<ValidationResult>("/api/v1/reports/validate", { config, parameters }),
  preview: (config: ReportConfig, p: RunParams = {}) =>
    api.post<ReportResult>("/api/v1/reports/preview", { config, page: 1, page_size: 50, parameters: {}, ...p }),
  execute: (id: number, p: RunParams = {}) =>
    api.post<ReportResult>(`/api/v1/reports/${id}/execute`, { page: 1, page_size: 50, parameters: {}, ...p }),
  exportSaved: (id: number, format: string, parameters: Record<string, unknown> = {}) =>
    api.post<ExportJob>(`/api/v1/reports/${id}/export`, { format, parameters }),
  exportAdhoc: (config: ReportConfig, format: string, title: string, parameters: Record<string, unknown> = {}) =>
    api.post<ExportJob>("/api/v1/reports/export", { config, format, title, parameters }),
  dashboard: () => api.get<DashboardStats>("/api/v1/reports/dashboard/stats"),
  history: (q: { page?: number; page_size?: number; status?: string; execution_type?: string; report_id?: number } = {}) => {
    const p = new URLSearchParams();
    Object.entries(q).forEach(([k, v]) => v !== undefined && v !== "" && p.set(k, String(v)));
    return api.get<Paged<ExecutionLog>>(`/api/v1/reports/execution-history?${p.toString()}`);
  },
};

export const exportsApi = {
  status: (id: string) => api.get<ExportJob>(`/api/v1/exports/${id}`),
  list: () => api.get<ExportJob[]>("/api/v1/exports"),
  download: (job: ExportJob) => downloadFile(`/api/v1/exports/${job.id}/download`, job.file_name ?? `report.${job.export_format}`),
};

export type ScheduleBody = Omit<Schedule, "id" | "report_id" | "report_name" | "next_run_at" | "last_run_at" |
  "last_status" | "retry_count" | "description" | "running" | "name"> & { name?: string };

export const schedulesApi = {
  list: () => api.get<Schedule[]>("/api/v1/reports/schedules"),
  create: (reportId: number, body: ScheduleBody) => api.post<Schedule>(`/api/v1/reports/${reportId}/schedule`, body),
  update: (id: number, body: Partial<ScheduleBody>) => api.put<Schedule>(`/api/v1/reports/schedules/${id}`, body),
  remove: (id: number) => api.del<void>(`/api/v1/reports/schedules/${id}`),
  runNow: (id: number) => api.post<{ status: string }>(`/api/v1/reports/schedules/${id}/run`),
};

export const aiApi = {
  status: () => api.get<{ provider: string; model: string; enabled: boolean }>("/api/v1/ai/status"),
  generate: (prompt: string, module?: string) => api.post<AIGenerated>("/api/v1/ai/generate-report", { prompt, module }),
  modify: (config: ReportConfig, instruction: string) =>
    api.post<AIChatResponse & { config: ReportConfig }>("/api/v1/ai/modify-report", { config, instruction }),
  chat: (message: string, config?: ReportConfig | null) => api.post<AIChatResponse>("/api/v1/ai/chat", { message, config }),
  parseFilters: (module: string, prompt: string) =>
    api.post<{ filters: FilterGroup; explanation: string[]; provider: string; validation: ValidationResult }>(
      "/api/v1/ai/parse-filters", { module, prompt }),
  summarize: (body: { config?: ReportConfig; report_id?: number; parameters?: Record<string, unknown> }) =>
    api.post<AISummary>("/api/v1/ai/summarize-report", { parameters: {}, ...body }),
  anomalies: (module?: string | null) => api.post<AnomalyResult>("/api/v1/ai/detect-anomalies", { module: module || null }),
  suggestions: (module?: string) =>
    api.get<{ suggestions: Suggestion[] }>(`/api/v1/ai/report-suggestions${module ? `?module=${module}` : ""}`),
};

export const adminApi = {
  users: () => api.get<User[]>("/api/v1/admin/users"),
  createUser: (body: Record<string, unknown>) => api.post<User>("/api/v1/admin/users", body),
  updateUser: (id: number, body: Record<string, unknown>) => api.put<User>(`/api/v1/admin/users/${id}`, body),
  hierarchy: () => api.get<{ groups: { id: number; name: string }[]; legal_entities: { id: number; name: string }[];
    units: { id: number; name: string }[]; contractors: { id: number; name: string }[] }>("/api/v1/admin/hierarchy"),
  modules: () => api.get<{ id: number; key: string; name: string; fields: { id: number; key: string; display_name: string;
    data_type: string; category: string; is_active: boolean; is_sensitive: boolean; is_filterable: boolean;
    is_groupable: boolean; is_aggregatable: boolean; computed: boolean; synonyms?: string }[] }[]>("/api/v1/admin/metadata/modules"),
  updateField: (id: number, body: Record<string, unknown>) => api.put<{ updated: boolean }>(`/api/v1/admin/metadata/fields/${id}`, body),
};
