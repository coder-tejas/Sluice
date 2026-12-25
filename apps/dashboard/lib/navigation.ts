import { Activity, Boxes, BrainCircuit, ChartNoAxesCombined, CircleGauge, Cpu, Database, FlaskConical, KeyRound, LayoutDashboard, ScrollText, Settings, Sparkles, TestTube2, Workflow, BookOpen, Layers3 } from "lucide-react";
import type { LucideIcon } from "lucide-react";

export type NavItem = { label: string; href: string; icon: LucideIcon; planned?: boolean; shortcut?: string };
export type NavSection = { label: string; items: NavItem[] };

export const navigation: NavSection[] = [
  { label: "Platform", items: [
    { label: "Overview", href: "/", icon: LayoutDashboard, shortcut: "G O" },
    { label: "Models", href: "/models", icon: Boxes, shortcut: "G M" },
    { label: "Artifacts", href: "/artifacts", icon: Database, shortcut: "G A" },
    { label: "Deployments", href: "/deployments", icon: Layers3, shortcut: "G D" },
    { label: "Workers", href: "/workers", icon: Cpu },
  ]},
  { label: "AI", items: [
    { label: "Playground", href: "/playground", icon: Sparkles, shortcut: "G P" },
    { label: "RAG Studio", href: "/rag", icon: BrainCircuit, planned: true },
    { label: "Agent Studio", href: "/agents", icon: Workflow, planned: true },
    { label: "Fine-tuning", href: "/fine-tuning", icon: FlaskConical, planned: true },
    { label: "Evaluations", href: "/evaluations", icon: TestTube2, planned: true },
  ]},
  { label: "Operations", items: [
    { label: "Analytics", href: "/analytics", icon: ChartNoAxesCombined },
    { label: "Metrics", href: "/metrics", icon: CircleGauge },
    { label: "Logs", href: "/logs", icon: ScrollText, planned: true },
    { label: "Traces", href: "/traces", icon: Activity, planned: true },
  ]},
  { label: "Administration", items: [
    { label: "API Keys", href: "/api-keys", icon: KeyRound },
    { label: "Settings", href: "/settings", icon: Settings },
    { label: "Documentation", href: "/docs", icon: BookOpen },
  ]},
];

export const allNavItems = navigation.flatMap((section) => section.items);
export const pageTitles: Record<string, string> = {
  "/": "Overview",
  "/models": "Models",
  "/artifacts": "Artifacts",
  "/deployments": "Deployments",
  "/workers": "Workers",
  "/playground": "Playground",
  "/analytics": "Analytics",
  "/metrics": "Metrics",
  "/logs": "Logs",
  "/traces": "Traces",
  "/api-keys": "API Keys",
  "/settings": "Settings",
  "/docs": "Documentation",
  "/rag": "RAG Studio",
  "/agents": "Agent Studio",
  "/fine-tuning": "Fine-tuning",
  "/evaluations": "Evaluations",
};

export const plannedModuleMeta: Record<string, { title: string; description: string; icon: LucideIcon; apis: string[] }> = {
  "/rag": { title: "RAG Studio", description: "Build retrieval-augmented generation pipelines over registered embedding models.", icon: BrainCircuit, apis: ["datasets", "documents", "chunks", "embedding jobs", "retrieval evaluation"] },
  "/agents": { title: "Agent Studio", description: "Compose tool-using agents against deployed inference endpoints.", icon: Workflow, apis: ["agent definitions", "tool registries", "MCP servers", "runs", "run steps"] },
  "/fine-tuning": { title: "Fine-tuning", description: "Launch and monitor fine-tuning jobs on managed runtimes.", icon: FlaskConical, apis: ["training datasets", "jobs", "checkpoints", "resource profiles", "artifacts"] },
  "/evaluations": { title: "Evaluations", description: "Measure model quality with reproducible evaluation suites.", icon: TestTube2, apis: ["eval datasets", "eval suites", "runs", "scores", "comparisons"] },
  "/logs": { title: "Logs", description: "Search structured application logs across control-plane and router services.", icon: ScrollText, apis: ["log query", "saved searches", "live tail"] },
  "/traces": { title: "Traces", description: "Inspect OpenTelemetry traces for inference requests across services.", icon: Activity, apis: ["trace search", "span detail", "service map"] },
};
