import type { DataType } from "@/types";

const inr = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2, minimumFractionDigits: 2 });
const intFmt = new Intl.NumberFormat("en-IN");

export function formatValue(v: unknown, dataType?: DataType | string, format?: string | null): string {
  if (v === null || v === undefined || v === "") return "";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (typeof v === "number") {
    if (format === "currency") return `₹${inr.format(v)}`;
    if (format === "hours" || format === "number" || dataType === "decimal") return inr.format(v);
    if (Number.isInteger(v)) return intFmt.format(v);
    return inr.format(v);
  }
  if (typeof v === "string") {
    if (dataType === "date" && /^\d{4}-\d{2}-\d{2}$/.test(v)) return formatDate(v);
    if (dataType === "datetime" && /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}/.test(v)) {
      return `${formatDate(v.slice(0, 10))} ${v.slice(11, 16)}`;
    }
  }
  return String(v);
}

export function formatDate(iso: string): string {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  if (!y) return iso;
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${String(d).padStart(2, "0")}-${months[m - 1]}-${y}`;
}

export function formatDateTime(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso.includes("T") || iso.includes(" ") ? iso.replace(" ", "T") : iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-IN", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function relativeTime(iso?: string | null): string {
  if (!iso) return "never";
  const d = new Date(iso.replace(" ", "T"));
  const diff = (Date.now() - d.getTime()) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)} min ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} h ago`;
  return `${Math.floor(diff / 86400)} d ago`;
}

export const MODULE_LABEL: Record<string, string> = {
  contractor: "Contractor", contractor_licence: "Licence", employee: "Employee", work_order: "Work Order",
  attendance: "Attendance", payroll: "Payroll", compliance: "Compliance", violation: "Violation",
  organization: "Organization", department: "Department", designation: "Designation",
};
