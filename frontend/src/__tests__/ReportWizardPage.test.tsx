import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import ReportWizardPage from "@/pages/ReportWizardPage";
import { reportsApi } from "@/services";
import { renderWithProviders } from "@/test/fixtures";

vi.mock("@/services", async () => (await import("@/test/fixtures")).makeServices());
vi.mock("@/hooks/useAuth", async () => (await import("@/test/fixtures")).mockAuth());
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));

const next = () => screen.getByRole("button", { name: /^Next/ });

describe("Report wizard", () => {
  it("walks through all six steps, previews and saves", async () => {
    const user = userEvent.setup();
    renderWithProviders(<ReportWizardPage />, { route: "/wizard", path: "/wizard" });

    // Step 1 validation blocks navigation
    await user.click(next());
    expect(await screen.findByText(/at least 3 characters/)).toBeInTheDocument();
    expect(screen.getByText(/Step 1 of 6/)).toBeInTheDocument();

    await user.type(screen.getByLabelText("Report name *"), "Trichy employees");
    await screen.findByRole("option", { name: /Employee \(6 fields\)/ });
    await user.selectOptions(screen.getByLabelText("Report module *"), "employee");
    await user.click(next());

    // Step 2: default fields pre-selected
    expect(await screen.findByText(/Step 2 of 6/)).toBeInTheDocument();
    await screen.findByTestId("selected-employee_code");
    expect(screen.getByTestId("selected-unit_name")).toBeInTheDocument();
    await user.click(screen.getByLabelText("Basic Wage"));
    expect(screen.getByTestId("selected-basic_wage")).toBeInTheDocument();
    await user.click(next());

    expect(await screen.findByText(/Step 3 of 6/)).toBeInTheDocument();
    await user.click(next());
    expect(await screen.findByText(/Step 4 of 6/)).toBeInTheDocument();
    await user.click(next());
    expect(await screen.findByText(/Step 5 of 6/)).toBeInTheDocument();
    await user.click(next());

    // Step 6: server validation then preview
    expect(await screen.findByText(/Step 6 of 6/)).toBeInTheDocument();
    expect(reportsApi.validate).toHaveBeenCalled();
    const grid = await screen.findByTestId("result-grid");
    expect(within(grid).getByText("E001")).toBeInTheDocument();
    expect(screen.getByTestId("subtotal-row")).toBeInTheDocument();
    expect(screen.getByTestId("grand-total")).toBeInTheDocument();
    const previewCfg = vi.mocked(reportsApi.preview).mock.calls.at(-1)![0];
    expect(previewCfg.columns.map((c) => c.field)).toEqual(["employee_code", "employee_name", "unit_name", "basic_wage"]);

    await user.click(screen.getByRole("button", { name: /Save report/ }));
    await waitFor(() => expect(reportsApi.create).toHaveBeenCalled());
    const body = vi.mocked(reportsApi.create).mock.calls[0][0];
    expect(body).toMatchObject({ name: "Trichy employees", is_draft: false, visibility: "PRIVATE" });
    expect(body.config.module).toBe("employee");
  });

  it("blocks preview when server validation fails", async () => {
    vi.mocked(reportsApi.validate).mockResolvedValueOnce({ valid: false, errors: [{ path: "filters", message: "Unknown field" }], warnings: [] });
    const user = userEvent.setup();
    renderWithProviders(<ReportWizardPage />, {
      route: "/wizard", path: "/wizard",
      state: { ai: { name: "AI report", config: { module: "employee", columns: [{ field: "employee_code" }] } } },
    });
    // AI-generated configs land on the preview step for confirmation
    expect(await screen.findByText(/Step 6 of 6/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Grouping & Sorting/ }));
    await user.click(next());
    await user.click(next());
    expect(await screen.findByText(/Unknown field/)).toBeInTheDocument();
    expect(screen.getByText(/Step 5 of 6/)).toBeInTheDocument();
  });

  it("saves drafts", async () => {
    const user = userEvent.setup();
    renderWithProviders(<ReportWizardPage />, { route: "/wizard", path: "/wizard" });
    await user.type(screen.getByLabelText("Report name *"), "My draft");
    await screen.findByRole("option", { name: /Employee/ });
    await user.selectOptions(screen.getByLabelText("Report module *"), "employee");
    await user.click(screen.getByRole("button", { name: /Save draft/ }));
    await waitFor(() => expect(reportsApi.create).toHaveBeenCalledWith(expect.objectContaining({ name: "My draft", is_draft: true })));
  });
});
