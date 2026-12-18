import { describe, expect, it } from "vitest";
import { BY_KEY } from "@/test/fixtures";
import type { ReportConfig } from "@/types";
import { aggKey, countConditions, describeFilter, emptyConfig, isSummary, normalizeConfig, pruneConfig } from "@/utils/config";
import { moveColumn } from "@/components/wizard/StepFields";

describe("config utilities", () => {
  it("builds aggregate keys like the backend", () => {
    expect(aggKey({ field: "*", function: "COUNT" })).toBe("count__all");
    expect(aggKey({ field: "basic_wage", function: "SUM" })).toBe("sum__basic_wage");
  });

  it("detects summary mode", () => {
    const c = emptyConfig("employee");
    expect(isSummary(c)).toBe(false);
    expect(isSummary({ ...c, report_type: "SUMMARY" })).toBe(true);
  });

  it("counts and describes nested filters", () => {
    const c: ReportConfig = normalizeConfig({
      module: "employee",
      filters: { type: "group", logic: "AND", conditions: [
        { type: "condition", field: "unit_name", operator: "in", value: ["Trichy Plant"] },
        { type: "group", logic: "OR", conditions: [
          { type: "condition", field: "basic_wage", operator: "gt", value: 500 },
          { type: "condition", field: "date_of_joining", operator: "is_empty" },
        ] },
      ] },
    });
    expect(countConditions(c.filters)).toBe(3);
    const text = describeFilter(c.filters, BY_KEY);
    expect(text).toContain("Unit");
    expect(text).toContain("Trichy Plant");
    expect(text).toMatch(/OR/);
    // normalize assigns client ids for React keys
    expect(c.filters._id).toBeTruthy();
  });

  it("prunes references to unavailable fields", () => {
    const c = normalizeConfig({
      module: "employee",
      columns: [{ field: "employee_code", visible: true }, { field: "pan", visible: true }],
      sort: [{ field: "pan", direction: "asc" }],
      group_by: ["pan"],
    });
    const p = pruneConfig(c, BY_KEY);
    expect(p.columns.map((x) => x.field)).toEqual(["employee_code"]);
    expect(p.sort).toEqual([]);
    expect(p.group_by).toEqual([]);
  });

  it("reorders columns", () => {
    const cols = [{ field: "a" }, { field: "b" }, { field: "c" }];
    expect(moveColumn(cols, "c", "a").map((x) => x.field)).toEqual(["c", "a", "b"]);
  });
});
