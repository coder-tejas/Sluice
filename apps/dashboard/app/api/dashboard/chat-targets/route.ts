import { NextResponse } from "next/server";
import { serverConfig } from "@/lib/env";
export const dynamic = "force-dynamic";
type Snapshot = {
  models: Array<{ id: string; model_id: number }>;
  deployments: Array<{ deployment_id: number; model_id: number; version_id: number; model: string; model_version: string; capabilities: string[] }>;
};
let cache: { at: number; targets: unknown[] } | null = null;
export async function GET() {
  if (cache && Date.now() - cache.at < 10_000) return NextResponse.json({ targets: cache.targets, cached: true });
  if (!serverConfig.internalToken) return NextResponse.json({ targets: [], reason: "SLUICE_INTERNAL_TOKEN is not configured" });
  try {
    const response = await fetch(new URL("/v1/routing/snapshot", serverConfig.controlPlaneUrl), {
      headers: { "x-internal-token": serverConfig.internalToken },
      cache: "no-store",
      signal: AbortSignal.timeout(4000),
    });
    if (!response.ok) throw new Error(`routing snapshot ${response.status}`);
    const snapshot = await response.json() as Snapshot;
    const modelNames = new Map(snapshot.models.map((model) => [model.model_id, model.id]));
    const targets = snapshot.deployments
      .filter((deployment) => deployment.capabilities.includes("chat"))
      .map((deployment) => ({
        modelSlug: deployment.model,
        modelName: modelNames.get(deployment.model_id) ?? deployment.model,
        version: deployment.model_version,
        deploymentId: deployment.deployment_id,
        deploymentName: `${deployment.model} @ ${deployment.model_version}`,
        capabilities: deployment.capabilities,
      }));
    cache = { at: Date.now(), targets };
    return NextResponse.json({ targets, cached: false });
  } catch {
    if (cache) return NextResponse.json({ targets: cache.targets, cached: true, stale: true });
    return NextResponse.json({ targets: [], reason: "Ready routing targets are unavailable" }, { status: 503 });
  }
}
