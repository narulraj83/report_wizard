// Thin fetch wrapper: JSON, bearer token, structured errors.
import type { ValidationIssue } from "@/types";

const TOKEN_KEY = "clms.token";
export const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? "";

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t: string) => localStorage.setItem(TOKEN_KEY, t),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

export class ApiError extends Error {
  status: number;
  errors: ValidationIssue[];
  constructor(status: number, message: string, errors: ValidationIssue[] = []) {
    super(message);
    this.status = status;
    this.errors = errors;
  }
}

let onUnauthorized: (() => void) | null = null;
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn;
}

function messageFrom(body: unknown, fallback: string): { message: string; errors: ValidationIssue[] } {
  if (body && typeof body === "object") {
    const b = body as { detail?: unknown; errors?: ValidationIssue[] };
    if (Array.isArray(b.errors)) {
      return { message: typeof b.detail === "string" ? b.detail : fallback, errors: b.errors };
    }
    if (typeof b.detail === "string") return { message: b.detail, errors: [] };
    if (Array.isArray(b.detail)) {
      const errs = (b.detail as { loc?: unknown[]; msg?: string }[]).map((d) => ({
        path: (d.loc ?? []).filter((x) => x !== "body").join("."),
        message: d.msg ?? "Invalid value",
      }));
      return { message: errs.map((e) => `${e.path}: ${e.message}`).join("; ") || fallback, errors: errs };
    }
  }
  return { message: fallback, errors: [] };
}

export async function request<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = tokenStore.get();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let body = init.body;
  if (init.json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(init.json, (k, v) => (k === "_id" ? undefined : v));
  }
  const res = await fetch(`${API_BASE}${path}`, { ...init, headers, body });
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) {
    if (res.status === 401 && path !== "/api/v1/auth/login") onUnauthorized?.();
    const { message, errors } = messageFrom(data, `Request failed (${res.status})`);
    throw new ApiError(res.status, message, errors);
  }
  return data as T;
}

export const api = {
  get: <T>(p: string) => request<T>(p),
  post: <T>(p: string, json?: unknown) => request<T>(p, { method: "POST", json: json ?? {} }),
  put: <T>(p: string, json?: unknown) => request<T>(p, { method: "PUT", json: json ?? {} }),
  del: <T>(p: string) => request<T>(p, { method: "DELETE" }),
};

/** Download a protected file (adds the bearer token) and trigger a browser save. */
export async function downloadFile(url: string, fallbackName: string) {
  const token = tokenStore.get();
  const res = await fetch(`${API_BASE}${url}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) throw new ApiError(res.status, `Download failed (${res.status})`);
  const blob = await res.blob();
  const cd = res.headers.get("content-disposition") ?? "";
  const m = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(cd);
  const name = m ? decodeURIComponent(m[1]) : fallbackName;
  const href = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = href;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}
