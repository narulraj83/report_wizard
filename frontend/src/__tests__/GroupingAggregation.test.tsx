import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { StepAggregation } from "@/components/wizard/StepAggregation";
import { StepGrouping } from "@/components/wizard/StepGrouping";
import { BY_KEY, FIELDS, renderWithProviders } from "@/test/fixtures";
import type { ReportConfig } from "@/types";
import { emptyConfig } from "@/utils/config";

let latest: ReportConfig;
function Harness({ initial }: { initial?: Partial<ReportConfig> }) {
  const [config, set] = useState<ReportConfig>({ ...emptyConfig("employee"), ...initial });
  latest = config;
  const props = { config, setConfig: (u: (c: ReportConfig) => ReportConfig) => set(u), fields: FIELDS, byKey: BY_KEY };
  return <><StepGrouping {...props} /><StepAggregation {...props} /></>;
}

describe("Grouping, sorting and aggregation", () => {
  it("adds a group level, switching to a grouped report with a record count", async () => {
    const user = userEvent.setup();
    renderWithProviders(<Harness />);
    await user.click(screen.getByRole("button", { name: /Add group level/ }));
    expect(latest.group_by).toEqual(["unit_name"]);
    expect(latest.report_type).toBe("GROUPED");
    expect(latest.aggregations).toEqual([{ field: "*", function: "COUNT", label: null }]);
    await user.click(screen.getByRole("button", { name: /Add group level/ }));
    expect(latest.group_by).toEqual(["unit_name", "status"]);
    await user.click(screen.getAllByRole("button", { name: "Move down" })[0]);
    expect(latest.group_by).toEqual(["status", "unit_name"]);
  });

  it("supports multiple sort conditions", async () => {
    const user = userEvent.setup();
    renderWithProviders(<Harness />);
    await user.click(screen.getByRole("button", { name: /Add sort condition/ }));
    await user.click(screen.getByRole("button", { name: /Add sort condition/ }));
    expect(screen.getAllByTestId("sort-row")).toHaveLength(2);
    await user.selectOptions(screen.getByLabelText("Sort direction 2"), "desc");
    expect(latest.sort).toEqual([{ field: "employee_code", direction: "asc" }, { field: "employee_name", direction: "desc" }]);
  });

  it("configures aggregations, summary mode and HAVING", async () => {
    const user = userEvent.setup();
    renderWithProviders(<Harness initial={{ group_by: ["unit_name"], report_type: "GROUPED" }} />);
    await user.click(screen.getByRole("button", { name: /Add aggregation/ }));
    expect(latest.aggregations).toEqual([{ field: "basic_wage", function: "SUM", label: null }]);
    await user.selectOptions(screen.getByLabelText("Function 1"), "AVG");
    expect(latest.aggregations[0].function).toBe("AVG");

    await user.click(screen.getByRole("radio", { name: /Summary/ }));
    expect(latest.report_type).toBe("SUMMARY");
    await user.click(screen.getByRole("button", { name: /Add group condition/ }));
    expect(latest.having).toEqual([{ aggregate: "avg__basic_wage", operator: "gt", value: 0 }]);

    // in summary mode sorting is limited to group fields and aggregates
    const sortOptions = () => Array.from((screen.getByLabelText("Sort field 1") as HTMLSelectElement).options).map((o) => o.value);
    await user.click(screen.getByRole("button", { name: /Add sort condition/ }));
    expect(sortOptions()).toEqual(["unit_name", "avg__basic_wage"]);

    await user.click(screen.getByRole("radio", { name: /Bar/ }));
    expect(latest.chart).toMatchObject({ type: "bar", x_field: "unit_name" });
  });
});
