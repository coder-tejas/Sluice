import { NextResponse } from "next/server";
import { serverConfig } from "@/lib/env";
export const dynamic = "force-dynamic";
export async function GET() {
  return NextResponse.json({
    environment: serverConfig.environment,
    artifact: {
      multipartThresholdBytes: serverConfig.artifactMultipartThresholdBytes,
      partSizeBytes: serverConfig.artifactPartSizeBytes,
      quotaBytes: serverConfig.artifactQuotaBytes,
    },
    links: { grafana: serverConfig.grafanaUrl, prometheusConfigured: Boolean(serverConfig.prometheusUrl) },
  });
}
