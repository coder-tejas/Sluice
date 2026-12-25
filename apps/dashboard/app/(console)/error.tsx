"use client";
import { useEffect } from "react";
import { Button } from "@/components/ui/button";
export default function ConsoleError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => { console.error("console_route_error", error); }, [error]);
  return <div className="grid min-h-[60vh] place-items-center"><div className="max-w-md text-center"><div className="text-2xs uppercase tracking-[0.15em] text-destructive">Console error</div><h1 className="mt-2 text-xl font-semibold">This view could not be rendered.</h1><p className="mt-2 text-sm text-muted-foreground">Nothing was written to the backend unless an action explicitly succeeded.</p><Button className="mt-5" onClick={reset}>Retry view</Button></div></div>;
}
