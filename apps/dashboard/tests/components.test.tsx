import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import userEvent from "@testing-library/user-event";
import { StatusBadge } from "@/components/shared/status-badge";
import { EmptyState } from "@/components/shared/empty-state";
import { Boxes } from "lucide-react";
import ModelsPage from "@/app/(console)/models/page";
const useModels = vi.fn();
vi.mock("@/lib/api/hooks", () => ({ useModels: () => useModels(), queryKeys: { models: ["models"] } }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/components/models/model-form", () => ({ ModelForm: () => <button>Register model</button> }));
describe("console states", () => {
  beforeEach(() => useModels.mockReset());
  it("renders status with text, not colour alone", () => {
    const { container } = render(<StatusBadge status="failed" />);
    expect(screen.getByText("Failed")).toBeInTheDocument();
    expect(container.querySelector("svg")).toBeTruthy();
  });
  it("renders an actionable empty state", async () => {
    const action = vi.fn();
    render(<EmptyState icon={Boxes} title="No models" description="Register one" action={<button onClick={action}>Register</button>} />);
    await userEvent.click(screen.getByRole("button", { name: "Register" }));
    expect(action).toHaveBeenCalledOnce();
  });
  function renderPage() { const client = new QueryClient({ defaultOptions: { queries: { retry: false } } }); return render(<QueryClientProvider client={client}><ModelsPage /></QueryClientProvider>); }
  it("renders the model loading state", () => {
    useModels.mockReturnValue({ data: undefined, isLoading: true, isError: false, refetch: vi.fn() });
    renderPage();
    expect(screen.getByText("Models")).toBeInTheDocument();
    expect(screen.queryByText("No models registered")).not.toBeInTheDocument();
  });
  it("renders a normalized API error with retry", async () => {
    const refetch = vi.fn();
    useModels.mockReturnValue({ data: undefined, isLoading: false, isError: true, error: new Error("control plane unavailable"), refetch });
    renderPage();
    expect(screen.getByRole("alert")).toHaveTextContent("control plane unavailable");
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(refetch).toHaveBeenCalled();
  });
  it("renders a real empty registry state", () => {
    useModels.mockReturnValue({ data: [], isLoading: false, isError: false, refetch: vi.fn() });
    renderPage();
    expect(screen.getByText("No models registered")).toBeInTheDocument();
  });
});
