import type { components } from "@Sluice/types";

type Schemas = components["schemas"];

export type Model = Schemas["ModelRead"];
export type ModelVersion = Schemas["ModelVersionRead"];
export type Artifact = Schemas["ArtifactRead"];
export type ArtifactUpload = Schemas["ArtifactUploadRead"];
export type ArtifactDownload = Schemas["ArtifactDownload"];
export type Deployment = Schemas["DeploymentRead"];
export type DeploymentStatus = Schemas["DeploymentStatus"];
export type Runtime = Schemas["RuntimeRead"];
export type UsageSummary = Schemas["UsageSummary"];
export type UsageRecord = Schemas["UsageRecordRead"];
export type ApiKey = Schemas["ApiKeyRead"];
export type ApiKeyCreated = Schemas["ApiKeyCreated"];

export type HealthStatus = { status: "ok" | "ready" };
export type ChatRole = "system" | "user" | "assistant";
export type ChatMessage = {
  id: string;
  role: ChatRole;
  content: string;
  createdAt: string;
  stats?: InferenceStats;
  error?: string;
};
export type InferenceStats = {
  timeToFirstTokenMs?: number;
  totalMs?: number;
  promptTokens?: number;
  completionTokens?: number;
  totalTokens?: number;
  tokensPerSecond?: number;
  finishReason?: string;
  model?: string;
  deploymentId?: number;
  requestId?: string;
};

export type CatalogModel = Model & { versions: ModelVersion[] };
