"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { AlertCircle, Bot, Copy, Download, Eraser, KeyRound, Loader2, RefreshCw, Send, Settings2, Square, User, Braces, Activity, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/components/shared/page-header";
import { Markdown } from "@/components/playground/markdown";
import { CodeBlock } from "@/components/shared/code-block";
import { StatusBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Card } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Badge } from "@/components/ui/badge";
import { useChatTargets } from "@/lib/api/hooks";
import { createSseParser } from "@/lib/sse";
import type { ChatMessage, InferenceStats } from "@/lib/types";
import { cn, formatDuration, formatNumber } from "@/lib/utils";

type Target = { modelSlug: string; modelName: string; version: string; deploymentId: number; deploymentName: string };
type Settings = { system: string; temperature: number; topP: number; maxTokens: string; stop: string };
const defaultSettings: Settings = { system: "You are Sluice, a precise and helpful AI infrastructure assistant. Answer concisely and use code blocks when useful.", temperature: 0.7, topP: 1, maxTokens: "", stop: "" };

export function Playground() {
  const chatTargets = useChatTargets();
  const targets = useMemo<Target[]>(() => (chatTargets.data?.targets ?? []).map((target) => ({ modelSlug: target.modelSlug, modelName: target.modelName, version: target.version, deploymentId: target.deploymentId, deploymentName: target.deploymentName })), [chatTargets.data]);
  const [targetKey, setTargetKey] = useState("");
  const target = targets.find((item) => item.modelSlug === targetKey) ?? targets[0];
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [settings, setSettings] = useState<Settings>(defaultSettings);
  const [apiKey, setApiKey] = useState("");
  const [keyDraft, setKeyDraft] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [eventLog, setEventLog] = useState<string[]>([]);
  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const startedRef = useRef(0);
  const firstTokenRef = useRef<number | null>(null);
  const usageRef = useRef<InferenceStats>({});
  const finishRef = useRef<string | undefined>(undefined);

  useEffect(() => {
    const saved = sessionStorage.getItem("sluice-router-key");
    if (saved) { setApiKey(saved); setKeyDraft(saved); }
  }, []);
  useEffect(() => { if (!targetKey && targets[0]) setTargetKey(targets[0].modelSlug); }, [targetKey, targets]);
  useEffect(() => { scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" }); }, [messages]);

  function saveKey() {
    const value = keyDraft.trim();
    setApiKey(value);
    if (value) sessionStorage.setItem("sluice-router-key", value); else sessionStorage.removeItem("sluice-router-key");
    toast.success(value ? "Router key loaded for this tab" : "Router key cleared", { description: value ? "Stored in sessionStorage only; it clears when the tab closes." : undefined });
  }

  async function generate(history: ChatMessage[], assistantId: string) {
    if (!target) { toast.error("No ready deployment is available for inference"); return; }
    if (!apiKey) { toast.error("Add a Sluice API key to use the playground"); return; }
    const controller = new AbortController();
    abortRef.current = controller;
    setStreaming(true); setEventLog([]);
    startedRef.current = performance.now(); firstTokenRef.current = null; usageRef.current = {}; finishRef.current = undefined;
    let content = "";
    let malformed = 0;
    const parser = createSseParser((event) => {
      if (event.data === "[DONE]") return;
      try {
        const payload = JSON.parse(event.data) as {
          error?: { message?: string };
          choices?: Array<{ delta?: { content?: string }; finish_reason?: string | null }>;
          usage?: { prompt_tokens?: number; completion_tokens?: number; total_tokens?: number };
        };
        if (payload.error?.message) throw new Error(payload.error.message);
        const delta = payload.choices?.[0]?.delta?.content ?? "";
        if (delta) {
          if (firstTokenRef.current == null) firstTokenRef.current = performance.now();
          content += delta;
          setMessages((current) => current.map((message) => message.id === assistantId ? { ...message, content } : message));
        }
        const finish = payload.choices?.[0]?.finish_reason;
        if (finish) finishRef.current = finish;
        if (payload.usage) usageRef.current = { promptTokens: payload.usage.prompt_tokens, completionTokens: payload.usage.completion_tokens, totalTokens: payload.usage.total_tokens };
        setEventLog((current) => [...current.slice(-30), event.data.slice(0, 500)]);
      } catch (error) {
        malformed += 1;
        setEventLog((current) => [...current.slice(-30), `Malformed event: ${error instanceof Error ? error.message : "parse failure"}`]);
      }
    });

    try {
      const body: Record<string, unknown> = {
        model: target.modelSlug,
        messages: [
          ...(settings.system.trim() ? [{ role: "system", content: settings.system.trim() }] : []),
          ...history.map(({ role, content: messageContent }) => ({ role, content: messageContent })),
        ],
        temperature: settings.temperature,
        top_p: settings.topP,
        stream: true,
        stream_options: { include_usage: true },
      };
      if (settings.maxTokens) body.max_tokens = Number(settings.maxTokens);
      const stop = settings.stop.split(/[\n,]+/).map((value) => value.trim()).filter(Boolean);
      if (stop.length) body.stop = stop;

      const response = await fetch("/api/router/v1/chat/completions", { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${apiKey}`, Accept: "text/event-stream" }, body: JSON.stringify(body), signal: controller.signal });
      if (!response.ok) {
        const text = await response.text();
        let message = `Router returned ${response.status}`;
        try { const parsed = JSON.parse(text) as { error?: { message?: string }; detail?: string }; message = parsed.error?.message ?? parsed.detail ?? message; } catch { /* non-json error */ }
        throw new Error(message);
      }
      if (!response.body) throw new Error("The router returned an empty response body");
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        parser.push(decoder.decode(value, { stream: true }));
      }
      parser.push(decoder.decode());
      parser.flush();
      const totalMs = performance.now() - startedRef.current;
      const stats: InferenceStats = {
        timeToFirstTokenMs: firstTokenRef.current == null ? undefined : Math.round(firstTokenRef.current - startedRef.current),
        totalMs: Math.round(totalMs),
        promptTokens: usageRef.current.promptTokens,
        completionTokens: usageRef.current.completionTokens,
        totalTokens: usageRef.current.totalTokens,
        tokensPerSecond: usageRef.current.completionTokens && firstTokenRef.current ? usageRef.current.completionTokens / ((performance.now() - firstTokenRef.current) / 1000) : undefined,
        finishReason: finishRef.current,
        model: target.modelSlug,
        deploymentId: target.deploymentId,
        requestId: response.headers.get("x-request-id") ?? undefined,
      };
      setMessages((current) => current.map((message) => message.id === assistantId ? { ...message, stats } : message));
      if (malformed) toast.warning(`${malformed} malformed SSE event${malformed === 1 ? "" : "s"} ignored`);
    } catch (error) {
      const aborted = error instanceof DOMException && error.name === "AbortError";
      const message = aborted ? "Generation stopped." : error instanceof Error ? error.message : "The inference request failed";
      setMessages((current) => current.map((item) => item.id === assistantId ? { ...item, content: item.content || (aborted ? "" : ""), error: message, stats: { timeToFirstTokenMs: firstTokenRef.current ? Math.round(firstTokenRef.current - startedRef.current) : undefined, totalMs: Math.round(performance.now() - startedRef.current), promptTokens: usageRef.current.promptTokens, completionTokens: usageRef.current.completionTokens, totalTokens: usageRef.current.totalTokens, model: target.modelSlug, deploymentId: target.deploymentId } } : item));
      if (!aborted) toast.error("Generation failed", { description: message });
    } finally {
      setStreaming(false); abortRef.current = null;
    }
  }

  function send() {
    if (!input.trim() || streaming) return;
    if (!apiKey) { toast.error("Add a Sluice API key above the conversation"); return; }
    const user: ChatMessage = { id: crypto.randomUUID(), role: "user", content: input.trim(), createdAt: new Date().toISOString() };
    const assistant: ChatMessage = { id: crypto.randomUUID(), role: "assistant", content: "", createdAt: new Date().toISOString() };
    const history = [...messages.filter((message) => !message.error), user];
    setMessages([...history, assistant]); setInput("");
    void generate(history, assistant.id);
  }
  function regenerate() {
    if (streaming) return;
    const lastAssistant = [...messages].reverse().find((message) => message.role === "assistant");
    if (!lastAssistant) return;
    const withoutLast = messages.filter((message) => message.id !== lastAssistant.id);
    const lastUserIndex = withoutLast.map((message) => message.role).lastIndexOf("user");
    if (lastUserIndex < 0) return;
    const history = withoutLast.slice(0, lastUserIndex + 1);
    const assistant: ChatMessage = { id: crypto.randomUUID(), role: "assistant", content: "", createdAt: new Date().toISOString() };
    setMessages([...history, assistant]);
    void generate(history, assistant.id);
  }
  function clear() { if (streaming) abortRef.current?.abort(); setMessages([]); setEventLog([]); }
  function exportChat() {
    const data = { exportedAt: new Date().toISOString(), model: target?.modelSlug, settings, messages };
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob); const anchor = document.createElement("a"); anchor.href = url; anchor.download = `sluice-chat-${Date.now()}.json`; anchor.click(); URL.revokeObjectURL(url);
  }
  const lastStats = [...messages].reverse().find((message) => message.stats)?.stats;
  const lastAssistant = [...messages].reverse().find((message) => message.role === "assistant");
  const requestBody = { model: target?.modelSlug ?? "<model>", messages: settings.system ? [{ role: "system", content: settings.system }, ...messages.filter((message) => !message.error).map(({ role, content }) => ({ role, content }))] : messages.filter((message) => !message.error).map(({ role, content }) => ({ role, content })), temperature: settings.temperature, top_p: settings.topP, ...(settings.maxTokens ? { max_tokens: Number(settings.maxTokens) } : {}), stream: true };
  const curl = `curl http://localhost:8001/v1/chat/completions \\\n  -H "Authorization: Bearer $SLUICE_API_KEY" \\\n  -H "Content-Type: application/json" \\\n  -d '${JSON.stringify(requestBody)}'`;

  return (
    <div className="space-y-4">
      <PageHeader eyebrow="AI" title="Playground" description="Stream real chat completions through Sluice's OpenAI-compatible router. Browser timing and server-reported usage are labeled separately." actions={<div className="flex gap-2"><Button variant="outline" size="sm" onClick={clear} disabled={!messages.length}><Eraser />Clear</Button><Button variant="outline" size="sm" onClick={exportChat} disabled={!messages.length}><Download />Export</Button></div>} />
      {!targets.length && !chatTargets.isLoading ? <div className="flex items-start gap-2 rounded-md border border-warning/30 bg-warning/5 p-3 text-xs"><AlertCircle className="mt-0.5 size-4 text-warning" /><div><div className="font-medium">No ready inference deployment</div><p className="mt-0.5 text-muted-foreground">Register a model version and start a deployment first. The playground only targets READY routing entries.</p><Link href="/deployments" className="mt-2 inline-block text-primary hover:underline">Open deployments</Link></div></div> : null}
      <Card className="flex flex-col gap-2 p-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-1 flex-col gap-2 sm:flex-row sm:items-center">
          <div className="flex items-center gap-2"><Sparkles className="size-4 text-primary" /><span className="text-xs font-medium">Target</span></div>
          <Select value={targetKey} onValueChange={setTargetKey}><SelectTrigger className="h-8 w-full text-xs sm:w-[300px]" aria-label="Model target"><SelectValue placeholder="No ready models" /></SelectTrigger><SelectContent>{targets.map((item) => <SelectItem key={`${item.modelSlug}-${item.deploymentId}`} value={item.modelSlug}>{item.modelName} @ {item.version}</SelectItem>)}</SelectContent></Select>
          {target ? <div className="flex items-center gap-2"><StatusBadge status="ready" label={`Deployment #${target.deploymentId}`} /><span className="mono hidden text-[10px] text-muted-foreground sm:inline">{target.modelSlug}</span></div> : null}
        </div>
        <div className="flex items-center gap-2"><KeyRound className="size-3.5 text-muted-foreground" /><Input type="password" value={keyDraft} onChange={(event) => setKeyDraft(event.target.value)} placeholder="sk-sluice-…" className="h-8 w-[200px] text-xs" aria-label="Router API key" /><Button size="sm" variant="outline" onClick={saveKey} disabled={keyDraft === apiKey}>{apiKey ? "Update key" : "Use key"}</Button></div>
      </Card>
      <div className="grid gap-4 xl:grid-cols-[260px_minmax(0,1fr)_300px]">
        <Card className="h-fit p-4">
          <div className="mb-3 flex items-center gap-2 text-xs font-medium"><Settings2 className="size-4" />Parameters</div>
          <div className="space-y-4">
            <div className="space-y-1.5"><Label htmlFor="system-prompt">System prompt</Label><Textarea id="system-prompt" value={settings.system} onChange={(event) => setSettings({ ...settings, system: event.target.value })} className="min-h-24 text-xs" /></div>
            <div className="space-y-1.5"><div className="flex justify-between"><Label htmlFor="temperature">Temperature</Label><span className="mono text-2xs text-muted-foreground">{settings.temperature.toFixed(1)}</span></div><input id="temperature" type="range" min="0" max="2" step="0.1" value={settings.temperature} onChange={(event) => setSettings({ ...settings, temperature: Number(event.target.value) })} className="w-full accent-primary" /></div>
            <div className="space-y-1.5"><div className="flex justify-between"><Label htmlFor="top-p">Top-p</Label><span className="mono text-2xs text-muted-foreground">{settings.topP.toFixed(2)}</span></div><input id="top-p" type="range" min="0.01" max="1" step="0.01" value={settings.topP} onChange={(event) => setSettings({ ...settings, topP: Number(event.target.value) })} className="w-full accent-primary" /></div>
            <div className="space-y-1.5"><Label htmlFor="max-tokens">Max tokens</Label><Input id="max-tokens" type="number" min="1" placeholder="Runtime default" value={settings.maxTokens} onChange={(event) => setSettings({ ...settings, maxTokens: event.target.value })} className="h-8 text-xs" /></div>
            <div className="space-y-1.5"><Label htmlFor="stop">Stop sequences</Label><Textarea id="stop" placeholder="One per line or comma-separated" value={settings.stop} onChange={(event) => setSettings({ ...settings, stop: event.target.value })} className="min-h-16 text-xs" /></div>
          </div>
        </Card>
        <Card className="flex min-h-[620px] flex-col overflow-hidden">
          <div className="flex items-center justify-between border-b px-4 py-2.5"><div className="flex items-center gap-2 text-xs font-medium"><Bot className="size-4" />Conversation</div><div className="flex items-center gap-1">{streaming ? <Button size="sm" variant="outline" onClick={() => abortRef.current?.abort()}><Square />Stop</Button> : <Button size="sm" variant="ghost" onClick={regenerate} disabled={!messages.length}><RefreshCw />Regenerate</Button>}</div></div>
          <div ref={scrollRef} className="flex-1 space-y-5 overflow-y-auto p-4" aria-live="polite">
            {!messages.length ? <div className="flex h-full min-h-[420px] flex-col items-center justify-center text-center"><div className="grid size-10 place-items-center rounded-lg border bg-muted/30"><Bot className="size-5 text-muted-foreground" /></div><h3 className="mt-3 text-sm font-medium">Start a conversation</h3><p className="mt-1 max-w-sm text-xs leading-5 text-muted-foreground">Messages stream directly from the selected Sluice deployment. The server&apos;s usage block appears when the runtime provides authoritative token counts.</p></div> : messages.map((message) => <div key={message.id} className={cn("flex gap-3", message.role === "user" && "flex-row-reverse")}><div className={cn("grid size-7 shrink-0 place-items-center rounded-md border", message.role === "assistant" ? "bg-primary/10 text-primary" : "bg-muted text-muted-foreground")}>{message.role === "assistant" ? <Bot className="size-3.5" /> : <User className="size-3.5" />}</div><div className={cn("min-w-0 max-w-[88%]", message.role === "user" && "text-right")}><div className={cn("inline-block rounded-lg border px-3.5 py-2.5 text-left text-sm", message.role === "user" ? "bg-muted/50" : "bg-card")}>{message.role === "assistant" ? <Markdown content={message.content} /> : <span className="whitespace-pre-wrap">{message.content}</span>}</div>{message.error ? <div role="alert" className="mt-1.5 text-2xs text-destructive">{message.error}</div> : null}{message.stats ? <InlineStats stats={message.stats} /> : null}{message.role === "assistant" && message.content ? <button onClick={() => navigator.clipboard.writeText(message.content).then(() => toast.success("Response copied"))} className="mt-1 inline-flex items-center gap-1 text-2xs text-muted-foreground hover:text-foreground"><Copy className="size-3" />Copy</button> : null}</div></div>)}
            {streaming && !lastAssistant?.content ? <div className="flex items-center gap-2 pl-10 text-xs text-muted-foreground"><Loader2 className="size-3.5 animate-spin" />Waiting for the first token…</div> : null}
          </div>
          <div className="border-t p-3"><div className="relative"><Textarea value={input} onChange={(event) => setInput(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); send(); } }} placeholder="Send a message… (Enter to send, Shift+Enter for newline)" className="min-h-[84px] resize-none pr-12 text-sm" aria-label="Message" /><Button size="icon" className="absolute bottom-2 right-2" onClick={send} disabled={!input.trim() || streaming || !target} aria-label="Send message">{streaming ? <Loader2 className="animate-spin" /> : <Send />}</Button></div><div className="mt-1 flex items-center justify-between text-[9px] text-muted-foreground"><span>Model output can be incorrect. Do not send secrets.</span><span>TTFT is measured in your browser.</span></div></div>
        </Card>
        <Card className="h-fit overflow-hidden">
          <div className="border-b px-4 py-2.5 text-xs font-medium">Request inspector</div>
          <Tabs defaultValue="usage"><TabsList className="mx-3 mt-3"><TabsTrigger value="usage"><Activity className="mr-1 size-3" />Usage</TabsTrigger><TabsTrigger value="request"><Braces className="mr-1 size-3" />Request</TabsTrigger><TabsTrigger value="events">Events</TabsTrigger></TabsList>
            <TabsContent value="usage" className="p-3 pt-0"><div className="space-y-2 text-xs">{lastStats ? <><Stat label="Time to first token" value={lastStats.timeToFirstTokenMs == null ? "—" : `${formatDuration(lastStats.timeToFirstTokenMs)}`} detail="Browser measured" /><Stat label="Total generation" value={formatDuration(lastStats.totalMs)} detail="Browser measured" /><Stat label="Prompt tokens" value={formatNumber(lastStats.promptTokens)} detail="Server reported" /><Stat label="Completion tokens" value={formatNumber(lastStats.completionTokens)} detail="Server reported" /><Stat label="Tokens / second" value={lastStats.tokensPerSecond ? lastStats.tokensPerSecond.toFixed(1) : "—"} detail="Derived from server tokens + browser time" /><Stat label="Finish reason" value={lastStats.finishReason ?? "—"} detail="Server reported" /><Stat label="Model" value={lastStats.model ?? "—"} detail={`Deployment #${lastStats.deploymentId ?? "—"}`} /></> : <div className="rounded-md border border-dashed p-4 text-center text-2xs text-muted-foreground">Run a generation to inspect timing and token usage.</div>}</div></TabsContent>
            <TabsContent value="request" className="p-3 pt-0"><div className="space-y-2">{target ? <div className="rounded-md border p-2 text-2xs"><div className="text-muted-foreground">Deployment</div><div className="mt-0.5 font-medium">{target.deploymentName}</div><div className="mt-0.5 mono">{target.modelSlug} @ {target.version}</div></div> : null}<CodeBlock code={curl} language="bash" /></div></TabsContent>
            <TabsContent value="events" className="p-3 pt-0"><div className="max-h-[420px] space-y-1 overflow-y-auto rounded-md border bg-[#0d1117] p-2">{eventLog.length ? eventLog.map((line, index) => <pre key={`${index}-${line.slice(0, 10)}`} className="mono whitespace-pre-wrap break-all text-[9px] leading-4 text-zinc-400">{line}</pre>) : <div className="p-3 text-center text-2xs text-zinc-500">No SSE events yet.</div>}</div></TabsContent>
          </Tabs>
        </Card>
      </div>
    </div>
  );
}
function InlineStats({ stats }: { stats: InferenceStats }) {
  return <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[9px] text-muted-foreground"><Badge variant="outline">{stats.finishReason ?? "complete"}</Badge><span>TTFT {stats.timeToFirstTokenMs == null ? "—" : formatDuration(stats.timeToFirstTokenMs)}</span><span>·</span><span>{formatNumber(stats.promptTokens)} in / {formatNumber(stats.completionTokens)} out</span>{stats.tokensPerSecond ? <><span>·</span><span>{stats.tokensPerSecond.toFixed(1)} tok/s</span></> : null}</div>;
}
function Stat({ label, value, detail }: { label: string; value: string; detail: string }) {
  return <div className="flex items-start justify-between gap-3 border-b pb-2 last:border-0 last:pb-0"><div><div className="text-muted-foreground">{label}</div><div className="mt-0.5 text-[9px] text-muted-foreground/70">{detail}</div></div><span className="mono text-right text-[11px] font-medium">{value}</span></div>;
}
