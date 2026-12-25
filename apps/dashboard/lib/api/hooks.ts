"use client";

import { useQuery, useQueries, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api/client";
import type { ApiKey, ApiKeyCreated, Artifact, CatalogModel, Deployment, DeploymentStatus, Model, ModelVersion, Runtime, UsageRecord, UsageSummary } from "@/lib/types";

export const queryKeys = {
  health: ["health"] as const,
  models: ["models"] as const,
  catalog: ["catalog"] as const,
  chatTargets: ["chat-targets"] as const,
  model: (slug: string) => ["models", slug] as const,
  versions: (slug: string) => ["models", slug, "versions"] as const,
  artifacts: ["artifacts"] as const,
  deployments: ["deployments"] as const,
  deployment: (id: number) => ["deployments", id] as const,
  deploymentStatus: (id: number) => ["deployments", id, "status"] as const,
  runtimes: ["runtimes"] as const,
  usageSummary: (range: string) => ["usage", "summary", range] as const,
  usageRecords: (range: string) => ["usage", "records", range] as const,
  apiKeys: ["api-keys"] as const,
  metrics: ["observability", "metrics"] as const,
};

export function useHealth() {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: () => apiFetch<{ status: string }>("/v1/health/ready"),
    refetchInterval: 20_000,
    retry: 1,
  });
}

export function useModels() {
  return useQuery({ queryKey: queryKeys.models, queryFn: () => apiFetch<Model[]>("/v1/models?limit=500") });
}

export type ChatTarget = { modelSlug: string; modelName: string; version: string; deploymentId: number; deploymentName: string; capabilities: string[] };
export function useChatTargets() {
  return useQuery({ queryKey: queryKeys.chatTargets, queryFn: async () => { const response = await fetch("/api/dashboard/chat-targets", { cache: "no-store" }); if (!response.ok) throw new Error("Ready inference targets unavailable"); return response.json() as Promise<{ targets: ChatTarget[]; reason?: string }>; }, staleTime: 10_000, refetchInterval: 15_000 });
}

export function useCatalog() {
  return useQuery({ queryKey: queryKeys.catalog, queryFn: async () => { const response = await fetch("/api/dashboard/catalog", { cache: "no-store" }); if (!response.ok) throw new Error("Registry catalog unavailable"); return response.json() as Promise<{ models: CatalogModel[]; cached: boolean }>; }, staleTime: 15_000 });
}

export function useModel(slug: string) {
  return useQuery({ queryKey: queryKeys.model(slug), queryFn: () => apiFetch<Model>(`/v1/models/${encodeURIComponent(slug)}`), enabled: Boolean(slug) });
}

export function useVersions(slug: string) {
  return useQuery({ queryKey: queryKeys.versions(slug), queryFn: () => apiFetch<ModelVersion[]>(`/v1/models/${encodeURIComponent(slug)}/versions?limit=500`), enabled: Boolean(slug) });
}

export function useArtifacts() {
  return useQuery({ queryKey: queryKeys.artifacts, queryFn: () => apiFetch<Artifact[]>("/v1/artifacts?limit=500") });
}

export function useDeployments() {
  return useQuery({ queryKey: queryKeys.deployments, queryFn: () => apiFetch<Deployment[]>("/v1/deployments?limit=500"), refetchInterval: 10_000 });
}

export function useDeployment(id: number) {
  return useQuery({ queryKey: queryKeys.deployment(id), queryFn: () => apiFetch<Deployment>(`/v1/deployments/${id}`), enabled: id > 0, refetchInterval: 10_000 });
}

export function useDeploymentStatus(id: number, enabled = true) {
  return useQuery({
    queryKey: queryKeys.deploymentStatus(id),
    queryFn: () => apiFetch<DeploymentStatus>(`/v1/deployments/${id}/status`),
    enabled: enabled && id > 0,
    refetchInterval: 10_000,
    retry: 1,
  });
}

export function useDeploymentStatuses(deployments: Deployment[] | undefined) {
  return useQueries({
    queries: (deployments ?? []).map((deployment) => ({
      queryKey: queryKeys.deploymentStatus(deployment.id),
      queryFn: () => apiFetch<DeploymentStatus>(`/v1/deployments/${deployment.id}/status`),
      refetchInterval: 15_000,
      retry: 1,
    })),
  });
}

export function useRuntimes() {
  return useQuery({ queryKey: queryKeys.runtimes, queryFn: () => apiFetch<Runtime[]>("/v1/runtimes"), staleTime: 60_000 });
}

export type RangeKey = "1h" | "24h" | "7d" | "30d";
export const ranges: Record<RangeKey, { label: string; hours: number }> = {
  "1h": { label: "1 hour", hours: 1 },
  "24h": { label: "24 hours", hours: 24 },
  "7d": { label: "7 days", hours: 24 * 7 },
  "30d": { label: "30 days", hours: 24 * 30 },
};

function rangeQuery(range: RangeKey) {
  const end = new Date();
  const start = new Date(end.getTime() - ranges[range].hours * 3_600_000);
  return new URLSearchParams({ start: start.toISOString(), end: end.toISOString() }).toString();
}

export function useUsage(range: RangeKey) {
  const query = rangeQuery(range);
  const summary = useQuery({
    queryKey: queryKeys.usageSummary(range),
    queryFn: () => apiFetch<UsageSummary>(`/v1/usage/summary?${query}`),
    refetchInterval: 30_000,
  });
  const records = useQuery({
    queryKey: queryKeys.usageRecords(range),
    queryFn: () => apiFetch<UsageRecord[]>(`/v1/usage/records?limit=500&${query}`),
    refetchInterval: 30_000,
  });
  return { summary, records };
}

export function useApiKeys() {
  return useQuery({ queryKey: queryKeys.apiKeys, queryFn: () => apiFetch<ApiKey[]>("/v1/api-keys?limit=200") });
}

export function useCreateApiKey() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (name: string) => apiFetch<ApiKeyCreated>("/v1/api-keys", { method: "POST", body: JSON.stringify({ name }) }),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.apiKeys }),
  });
}

export function useRevokeApiKey() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => apiFetch<void>(`/v1/api-keys/${id}`, { method: "DELETE" }),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.apiKeys }),
  });
}

export function useObservabilityMetrics() {
  return useQuery({ queryKey: queryKeys.metrics, queryFn: async () => {
    const response = await fetch("/api/observability/metrics", { cache: "no-store" });
    if (!response.ok) throw new Error("Metrics endpoint unavailable");
    return response.json() as Promise<{ available: boolean; reason: string | null; metrics: Record<string, number | null>; fetchedAt: string }>;
  }, refetchInterval: 30_000 });
}
