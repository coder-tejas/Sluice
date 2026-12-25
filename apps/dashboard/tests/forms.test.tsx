import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ModelForm } from "@/components/models/model-form";
vi.mock("@/lib/api/hooks", () => ({ queryKeys: { models: ["models"] } }));
function wrap(ui: React.ReactNode) { return <QueryClientProvider client={new QueryClient()}><TooltipProvider>{ui}</TooltipProvider></QueryClientProvider>; }
import { TooltipProvider } from "@/components/ui/tooltip";
describe("registration forms", () => {
  it("validates model name and slug before making a request", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    render(wrap(<ModelForm />));
    await userEvent.click(screen.getByRole("button", { name: "Register model" }));
    const dialog = screen.getByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Register model" }));
    expect(await within(dialog).findByText("Name is required")).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});
