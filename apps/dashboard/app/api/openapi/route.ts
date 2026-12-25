import { NextResponse } from "next/server";
import { serverConfig } from "@/lib/env";
export const dynamic = "force-dynamic";
export async function GET() {
  try {
    const response = await fetch(new URL("/openapi.json", serverConfig.controlPlaneUrl), { cache: "no-store", signal: AbortSignal.timeout(5000) });
    if (!response.ok) return NextResponse.json({ error: "OpenAPI schema unavailable" }, { status: 502 });
    return new NextResponse(await response.text(), { headers: { "content-type": "application/json" } });
  } catch {
    return NextResponse.json({ error: "Control plane unavailable" }, { status: 503 });
  }
}
