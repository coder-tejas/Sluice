"use client";
import { useEffect } from "react";
import { Button } from "@/components/ui/button";
export default function ErrorBoundary({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => { console.error(error); }, [error]);
  return <div className="grid min-h-[60vh] place-items-center p-6"><div className="max-w-md text-center"><div className="text-2xs uppercase tracking-[0.15em] text-destructive">Console error</div><h1 className="mt-2 text-xl font-semibold">Something interrupted this view.</h1><p className="mt-2 text-sm text-muted-foreground">The dashboard captured the failure without discarding your local UI state.</p><Button className="mt-5" onClick={reset}>Retry view</Button></div></div>;
}
