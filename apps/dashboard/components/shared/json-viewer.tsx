"use client";
import dynamic from "next/dynamic";
import { Skeleton } from "@/components/ui/skeleton";
const Monaco = dynamic(() => import("@monaco-editor/react"), { ssr: false, loading: () => <Skeleton className="h-64 w-full" /> });
export function JsonViewer({ value, height = 280, readOnly = true }: { value: unknown; height?: number; readOnly?: boolean }) {
  return (
    <div className="overflow-hidden rounded-md border">
      <Monaco height={height} language="json" theme="vs-dark" value={JSON.stringify(value, null, 2)} options={{ readOnly, minimap: { enabled: false }, fontSize: 12, scrollBeyondLastLine: false, wordWrap: "on", padding: { top: 12 }, renderLineHighlight: "none", overviewRulerLanes: 0 }} />
    </div>
  );
}
