"use client";
import { CopyButton } from "@/components/shared/copy-button";
import { cn } from "@/lib/utils";
export function CodeBlock({ code, language, className }: { code: string; language?: string; className?: string }) {
  return (
    <div className={cn("faq-code overflow-hidden rounded-md border bg-[#0d1117]", className)}>
      <div className="flex items-center justify-between border-b border-white/10 px-3 py-1.5">
        <span className="mono text-2xs uppercase tracking-wider text-zinc-400">{language ?? "text"}</span>
        <CopyButton value={code} className="h-6 text-zinc-400 hover:bg-white/10 hover:text-zinc-100" />
      </div>
      <pre className="max-h-[520px] overflow-auto p-4 text-xs leading-6 text-zinc-200"><code>{code}</code></pre>
    </div>
  );
}
