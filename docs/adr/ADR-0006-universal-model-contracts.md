# ADR-0006: Universal model contracts and compatibility checks

## Context

The registry began as an LLM registry: `model_type` was a narrow enum, model
versions stored only a URI and a runtime hint, and deployment creation accepted
any version for the single llama.cpp adapter. That cannot support multiple
model categories or runtimes without silent incompatibility.

## Decision

Models carry an extensible `task` and JSON `metadata`; versions carry
`artifact_format`, optional SHA-256 checksum, size, and JSON metadata in
addition to the URI and runtime hint. Defaults are derived conservatively
(`llm`/`slm` → `text-generation`, `embedding` → `embeddings`, artifact suffix →
format) and can be overridden explicitly.

Every runtime adapter declares supported tasks, artifact formats, protocols,
and verified hardware. Deployment creation loads the model and version and
rejects combinations the runtime does not support with HTTP 422. Deployment
capabilities must also be supported by the runtime protocol and must satisfy
the model task.

The control plane never downloads or deserializes artifacts as part of this
check; it validates declared contracts only.

## Consequences

- Existing rows are backfilled by migration: tasks from `model_type`, artifact
  formats from URI/extension/deployment runtime.
- Legacy versions whose format cannot be determined remain `unknown` and are
  not deployable until re-registered with explicit or derivable metadata.
- Compatibility is honest but declaration-based: a wrong declaration surfaces
  at the worker. Capability probing remains a future runtime feature.
- New categories and formats are additive schema values, not migrations for
  every model architecture.
