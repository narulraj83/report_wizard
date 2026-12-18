import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";
import type { FieldInfo, ReportResult } from "@/types";

const base = { filterable: true, sortable: true, groupable: false, aggregatable: false, sensitive: false, is_default: false, aggregations: ["COUNT", "COUNT_DISTINCT"] };
export const FIELDS: FieldInfo[] = [
  { ...base, id: 1, key: "employee_code", display_name: "Employee Code", category: "Employee", data_type: "string", is_default: true,
    operators: ["eq", "neq", "contains", "in", "not_in", "is_empty", "is_not_empty"] } as FieldInfo,
  { ...base, id: 2, key: "employee_name", display_name: "Employee Name", category: "Employee", data_type: "string", is_default: true,
    operators: ["eq", "contains", "starts_with"] } as FieldInfo,
  { ...base, id: 3, key: "unit_name", display_name: "Unit", category: "Organization", data_type: "string", groupable: true, is_default: true,
    operators: ["eq", "neq", "in", "not_in"], lookup: "static", lookup_values: ["Madurai Plant", "Trichy Plant"] } as FieldInfo,
  { ...base, id: 4, key: "date_of_joining", display_name: "Date of Joining", category: "Employment", data_type: "date",
    operators: ["eq", "gt", "lt", "between", "is_empty"] } as FieldInfo,
  { ...base, id: 5, key: "basic_wage", display_name: "Basic Wage", category: "Wage", data_type: "decimal", aggregatable: true,
    aggregations: ["COUNT", "SUM", "AVG", "MIN", "MAX"], operators: ["eq", "gt", "gte", "lt", "lte", "between"] } as FieldInfo,
  { ...base, id: 6, key: "status", display_name: "Status", category: "Employment", data_type: "string", groupable: true,
    operators: ["eq", "in"], lookup: "static", lookup_values: ["Active", "Inactive"] } as FieldInfo,
];
export const BY_KEY = Object.fromEntries(FIELDS.map((f) => [f.key, f])) as Record<string, FieldInfo>;

export const RESULT: ReportResult = {
  columns: [
    { key: "employee_code", label: "Employee Code", data_type: "string", kind: "field" },
    { key: "basic_wage", label: "Basic Wage", data_type: "decimal", kind: "field", align: "right" },
  ],
  rows: [{ employee_code: "E001", basic_wage: 500 }, { employee_code: "E002", basic_wage: 650 }],
  display_rows: [
    { kind: "header", level: 0, field: "unit_name", value: "Madurai Plant" },
    { kind: "data", level: 0, row: { employee_code: "E001", basic_wage: 500 } },
    { kind: "data", level: 0, row: { employee_code: "E002", basic_wage: 650 } },
    { kind: "subtotal", level: 0, field: "unit_name", value: "Madurai Plant", group: { unit_name: "Madurai Plant" }, values: { sum__basic_wage: 1150 }, count: 2 },
  ],
  total_rows: 2, page: 1, page_size: 50, total_pages: 1, summary_mode: false,
  grand_total: { _rows: 2, sum__basic_wage: 1150 }, applied_filters: [], warnings: [], execution_ms: 12,
};

export const ADMIN = {
  id: 1, username: "admin", full_name: "Admin User", role: "ADMIN", scope_level: "ALL", scope_ids: [],
  permissions: ["report.create", "report.execute", "report.export", "report.schedule", "report.share", "field.sensitive", "ai.use", "admin"],
};

/** Factory for `vi.mock("@/services", ...)` – every API call is a vi.fn() with sensible defaults. */
export function makeServices() {
  return {
    metadataApi: {
      modules: vi.fn().mockResolvedValue([{ id: 1, key: "employee", name: "Employee", field_count: FIELDS.length }]),
      categories: vi.fn().mockResolvedValue([{ id: 1, code: "HR", name: "Workforce" }]),
      fields: vi.fn().mockResolvedValue({ module: { id: 1, key: "employee", name: "Employee", field_count: 6 }, fields: FIELDS }),
      values: vi.fn().mockResolvedValue({ values: ["Madurai Plant", "Trichy Plant"] }),
    },
    reportsApi: {
      get: vi.fn(), list: vi.fn(),
      create: vi.fn().mockImplementation(async (b: { name: string }) => ({ id: 99, name: b.name })),
      update: vi.fn().mockImplementation(async (id: number, b: { name: string }) => ({ id, name: b.name })),
      duplicate: vi.fn(),
      validate: vi.fn().mockResolvedValue({ valid: true, errors: [], warnings: [] }),
      preview: vi.fn().mockResolvedValue(RESULT),
      execute: vi.fn().mockResolvedValue(RESULT),
      exportAdhoc: vi.fn().mockResolvedValue({ id: "x1", status: "COMPLETED", export_format: "xlsx", file_name: "r.xlsx", row_count: 2 }),
      exportSaved: vi.fn().mockResolvedValue({ id: "x2", status: "COMPLETED", export_format: "pdf", file_name: "r.pdf", row_count: 2 }),
    },
    exportsApi: { status: vi.fn(), download: vi.fn().mockResolvedValue(undefined) },
    aiApi: {
      parseFilters: vi.fn(), generate: vi.fn(), chat: vi.fn(),
      summarize: vi.fn().mockResolvedValue({ summary: "2 employees", highlights: [], facts: {}, provider: "rules" }),
    },
    schedulesApi: {}, adminApi: {}, authApi: {},
  };
}

export function mockAuth(perms: string[] = ADMIN.permissions) {
  return {
    useAuth: () => ({ user: { ...ADMIN, permissions: perms }, loading: false, login: vi.fn(), logout: vi.fn(), has: (p: string) => perms.includes(p) }),
    PERM: { CREATE: "report.create", EXECUTE: "report.execute", EXPORT: "report.export", SCHEDULE: "report.schedule",
      SHARE: "report.share", SENSITIVE: "field.sensitive", AI: "ai.use", ADMIN: "admin" },
  };
}

export function renderWithProviders(ui: ReactElement, { route = "/", path = "*", state }: { route?: string; path?: string; state?: unknown } = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[{ pathname: route, state }]}>
        <Routes>
          <Route path={path} element={ui} />
          {path !== "*" && <Route path="*" element={<div data-testid="other-route" />} />}
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
