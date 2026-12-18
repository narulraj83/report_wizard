import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { StepFilters } from "@/components/wizard/FilterBuilder";
import { aiApi } from "@/services";
import { BY_KEY, FIELDS, renderWithProviders } from "@/test/fixtures";
import type { ReportConfig } from "@/types";
import { emptyConfig } from "@/utils/config";

vi.mock("@/services", async () => (await import("@/test/fixtures")).makeServices());

let latest: ReportConfig;
function Harness() {
  const [config, set] = useState<ReportConfig>(emptyConfig("employee"));
  latest = config;
  return <StepFilters config={config} setConfig={(u) => set(u)} fields={FIELDS} byKey={BY_KEY} />;
}

describe("Filter builder", () => {
  it("adds conditions, switches logic and nests groups", async () => {
    const user = userEvent.setup();
    renderWithProviders(<Harness />);
    await user.click(screen.getByRole("button", { name: /^Condition$/ }));
    expect(screen.getAllByTestId("filter-condition")).toHaveLength(1);
    expect(latest.filters.conditions[0]).toMatchObject({ field: "employee_code", operator: "eq" });

    // change field to a numeric one -> numeric operators and input
    await user.selectOptions(screen.getByLabelText("Filter field"), "basic_wage");
    await user.selectOptions(screen.getByLabelText("Operator"), "between");
    const inputs = screen.getAllByRole("spinbutton");
    expect(inputs).toHaveLength(2);
    fireEvent.change(inputs[0], { target: { value: "100" } });
    fireEvent.change(inputs[1], { target: { value: "900" } });
    expect(latest.filters.conditions[0]).toMatchObject({ field: "basic_wage", operator: "between", value: 100, value2: 900 });

    await user.click(screen.getAllByRole("radio", { name: "OR" })[0]);
    expect(latest.filters.logic).toBe("OR");

    await user.click(screen.getAllByRole("button", { name: /^Group$/ })[0]);
    expect(screen.getByTestId("filter-group-1")).toBeInTheDocument();
    expect(latest.filters.conditions[1]).toMatchObject({ type: "group", logic: "AND" });
  });

  it("uses no value input for null checks and multi-select for IN", async () => {
    const user = userEvent.setup();
    renderWithProviders(<Harness />);
    await user.click(screen.getByRole("button", { name: /^Condition$/ }));
    await user.selectOptions(screen.getByLabelText("Operator"), "is_empty");
    expect(screen.queryByLabelText("Value")).not.toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Filter field"), "unit_name");
    await user.selectOptions(screen.getByLabelText("Operator"), "in");
    await user.click(screen.getByLabelText("Select values"));
    await user.click(screen.getByLabelText("Trichy Plant"));
    expect(latest.filters.conditions[0]).toMatchObject({ field: "unit_name", operator: "in", value: ["Trichy Plant"] });
  });

  it("supports relative date tokens", async () => {
    const user = userEvent.setup();
    renderWithProviders(<Harness />);
    await user.click(screen.getByRole("button", { name: /^Condition$/ }));
    await user.selectOptions(screen.getByLabelText("Filter field"), "date_of_joining");
    await user.selectOptions(screen.getByLabelText("Value mode"), "token");
    expect((latest.filters.conditions[0] as { value: string }).value).toBe("@today");
  });

  it("applies AI-proposed filters only after confirmation", async () => {
    vi.mocked(aiApi.parseFilters).mockResolvedValue({
      filters: { type: "group", logic: "AND", conditions: [{ type: "condition", field: "unit_name", operator: "in", value: ["Trichy Plant"] }] },
      explanation: [], provider: "rules", validation: { valid: true, errors: [], warnings: [] },
    });
    const user = userEvent.setup();
    renderWithProviders(<Harness />);
    await user.type(screen.getByLabelText("Describe filters"), "employees in Trichy");
    await user.click(screen.getByRole("button", { name: /Suggest filters/ }));
    await screen.findByTestId("ai-filter-proposal");
    expect(latest.filters.conditions).toHaveLength(0); // not applied yet
    await user.click(screen.getByRole("button", { name: /Add to filters/ }));
    await waitFor(() => expect(latest.filters.conditions).toHaveLength(1));
    expect(aiApi.parseFilters).toHaveBeenCalledWith("employee", "employees in Trichy");
  });
});
