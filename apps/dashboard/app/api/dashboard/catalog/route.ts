import { NextResponse } from "next/server";
import { serverConfig } from "@/lib/env";
type CatalogModel = { id: number; slug: string };
type CatalogVersion = { id: number; model_id: number };
let cache: { at: number; models: unknown[] } | null = null;
export const dynamic = "force-dynamic";
export async function GET() {
  if (cache && Date.now() - cache.at < 15_000) return NextResponse.json({ models: cache.models, cached: true });
  try {
    const base = serverConfig.controlPlaneUrl;
    const modelsResponse = await fetch(new URL("/v1/models?limit=500", base), { cache: "no-store", signal: AbortSignal.timeout(5000) });
    if (!modelsResponse.ok) throw new Error(`models ${modelsResponse.status}`);
    const models = await modelsResponse.json() as CatalogModel[];
    const enriched = await Promise.all(models.map(async (model) => {
      const response = await fetch(new URL(`/v1/models/${encodeURIComponent(model.slug)}/versions?limit=500`, base), { cache: "no-store", signal: AbortSignal.timeout(5000) });
      const versions = response.ok ? await response.json() as CatalogVersion[] : [];
      return { ...model, versions };
    }));
    cache = { at: Date.now(), models: enriched };
    return NextResponse.json({ models: enriched, cached: false });
  } catch {
    if (cache) return NextResponse.json({ models: cache.models, cached: true, stale: true });
    return NextResponse.json({ error: "Registry catalog unavailable" }, { status: 503 });
  }
}
