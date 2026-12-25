"use client";
import { useState, type ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "next-themes";
import { Toaster } from "sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(() => new QueryClient({
    defaultOptions: {
      queries: { staleTime: 15_000, refetchOnWindowFocus: false, retry: (count, error) => count < (error instanceof Error && "status" in error && error.status === 404 ? 0 : 2) },
      mutations: { retry: false },
    },
  }));
  return (
    <ThemeProvider attribute="class" defaultTheme="dark" enableSystem disableTransitionOnChange>
      <QueryClientProvider client={client}>
        <TooltipProvider delayDuration={300}>{children}<Toaster theme="system" position="bottom-right" richColors closeButton /></TooltipProvider>
      </QueryClientProvider>
    </ThemeProvider>
  );
}
