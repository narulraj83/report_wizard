import type { FieldInfo, ReportConfig, Visibility } from "@/types";

export interface WizardInfo {
  name: string;
  description: string;
  category_id: number | null;
  visibility: Visibility;
  is_template: boolean;
}

export interface StepProps {
  config: ReportConfig;
  setConfig: (updater: (c: ReportConfig) => ReportConfig) => void;
  fields: FieldInfo[];
  byKey: Record<string, FieldInfo>;
}

export const STEPS = [
  { key: "info", title: "Report Information", short: "Info" },
  { key: "fields", title: "Field Selection", short: "Fields" },
  { key: "filters", title: "Filter Builder", short: "Filters" },
  { key: "grouping", title: "Grouping & Sorting", short: "Grouping" },
  { key: "aggregation", title: "Aggregation & Summary", short: "Summary" },
  { key: "preview", title: "Preview & Save", short: "Preview" },
] as const;
