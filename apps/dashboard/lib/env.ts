export const publicConfig = {
  environment: process.env.NEXT_PUBLIC_ENVIRONMENT ?? "development",
  artifactQuotaBytes: Number(process.env.NEXT_PUBLIC_ARTIFACT_QUOTA_BYTES ?? 0) || null,
  grafanaUrl: process.env.NEXT_PUBLIC_GRAFANA_URL ?? "",
};

export const serverConfig = {
  controlPlaneUrl: process.env.SLUICE_CONTROL_PLANE_URL ?? "http://localhost:8000",
  routerUrl: process.env.SLUICE_ROUTER_URL ?? "http://localhost:8001",
  prometheusUrl: process.env.SLUICE_PROMETHEUS_URL ?? "",
  grafanaUrl: process.env.SLUICE_GRAFANA_URL ?? "",
  environment: process.env.SLUICE_ENVIRONMENT ?? "development",
  internalToken: process.env.SLUICE_INTERNAL_TOKEN ?? "",
  artifactPartSizeBytes: Number(process.env.SLUICE_ARTIFACT_PART_SIZE_BYTES ?? 16 * 1024 * 1024),
  artifactMultipartThresholdBytes: Number(process.env.SLUICE_ARTIFACT_MULTIPART_THRESHOLD_BYTES ?? 64 * 1024 * 1024),
  artifactQuotaBytes: Number(process.env.SLUICE_ARTIFACT_STORAGE_QUOTA_BYTES ?? process.env.NEXT_PUBLIC_ARTIFACT_QUOTA_BYTES ?? 100 * 1024 * 1024 * 1024),
};
