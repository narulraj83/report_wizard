import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AIGeneratePanel } from "@/components/ai/AIGeneratePanel";
import { ExportMenu } from "@/components/report/ExportMenu";
import { ResultGrid } from "@/components/report/ResultGrid";
import { aiApi, exportsApi } from "@/services";
import { RESULT, renderWithProviders } from "@/test/fixtures";
import { emptyConfig } from "@/utils/config";

vi.mock("@/services", async () => (await import("@/test/fixtures")).makeServices());
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));

describe("Result grid", () => {
  it("renders grouped rows, subtotals, grand total and server-side sort/paging callbacks", async () => {
    const onSort = vi.fn();
    const user = userEvent.setup();
    renderWithProviders(<ResultGrid result={{ ...RESULT, total_pages: 3, total_rows: 120 }} onSortChange={onSort}
      onPageChange={vi.fn()} groupLabels={{ unit_name: "Unit" }} />);
    expect(screen.getByText(/Unit: Madurai Plant/)).toBeInTheDocument();
    expect(screen.getByTestId("subtotal-row")).toBeInTheDocument();
    expect(screen.getByTestId("grand-total")).toBeInTheDocument();
    await user.click(screen.getByText("Employee Code"));
    expect(onSort).toHaveBeenCalledWith([{ field: "employee_code", direction: "asc" }]);
    expect(screen.getByLabelText("Next page")).toBeEnabled();
  });
});

describe("Export", () => {
  it("starts an export and downloads the finished file", async () => {
    const start = vi.fn().mockResolvedValue({ id: "e1", status: "COMPLETED", export_format: "xlsx", file_name: "a.xlsx", row_count: 2 });
    const user = userEvent.setup();
    renderWithProviders(<ExportMenu start={start} />);
    await user.click(screen.getByRole("button", { name: /Excel/ }));
    await waitFor(() => expect(exportsApi.download).toHaveBeenCalled());
    expect(start).toHaveBeenCalledWith("xlsx");
  });
});

describe("AI report generation", () => {
  it("shows the proposed configuration and applies it only on confirmation", async () => {
    vi.mocked(aiApi.generate).mockResolvedValue({
      provider: "rules", name: "Trichy joiners", config: { ...emptyConfig("employee"), columns: [{ field: "employee_code", visible: true }] },
      explanation: ["Module: Employee", "Filter: Unit is Trichy Plant"], warnings: [], confidence: 0.8,
      validation: { valid: true, errors: [] }, requires_confirmation: true,
    });
    const onApply = vi.fn();
    const user = userEvent.setup();
    renderWithProviders(<AIGeneratePanel onApply={onApply} />);
    await user.type(screen.getByLabelText("Describe your report"), "Show employees from Trichy unit");
    await user.click(screen.getByRole("button", { name: /Generate/ }));
    const card = await screen.findByTestId("ai-result");
    expect(card).toHaveTextContent("Filter: Unit is Trichy Plant");
    expect(onApply).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: /Confirm & open in wizard/ }));
    expect(onApply).toHaveBeenCalledWith(expect.objectContaining({ module: "employee" }), "Trichy joiners", undefined);
  });
});
