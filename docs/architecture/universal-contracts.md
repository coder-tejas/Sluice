# Universal model contracts (M13)

Sluice separates what a model is from where and how it runs.

## Model

| Field | Meaning |
|---|---|
| `model_type` | Broad category (`llm`, `embedding`, `vision`, `traditional_ml`, ...). |
| `task` | Extensible task vocabulary (`text-generation`, `embeddings`, `reranking`, ...); derived from `model_type` when omitted. |
| `metadata` | Extensible JSON for family, architecture, license, provenance, input/output schema, tokenizer, precision, quantization, context length, and hardware requirements. |

The control plane does not interpret architecture-specific metadata. It stores
it, exposes it, and uses `task` for compatibility checks.

## Model version

| Field | Meaning |
|---|---|
| `runtime` | Registry-time runtime hint retained from M4-M12; not the deployment adapter. |
| `artifact_uri` | Location only. Sluice does not download it in the control plane. |
| `artifact_format` | Derived from the URI when omitted (`gguf`, `safetensors`, `onnx`, `pytorch`, `pickle`, `joblib`, `tensorflow`, `tensorrt`, `oci`, `unknown`, ...). |
| `artifact_checksum` | Optional SHA-256, normalized to `sha256:<hex>`. |
| `artifact_size_bytes` | Optional size; never trusted for scheduling without verification. |
| `metadata` | Extensible version metadata. |
| `runtime_config` | Runtime-specific configuration, never secrets in plaintext. |

Versions remain immutable. An optimized or transformed artifact becomes a new
version rather than overwriting the original (future M28/M29).

## Runtime capabilities

Each adapter declares:

- `tasks`: supported task names.
- `artifact_formats`: supported artifact formats.
- `protocols`: inference protocols (`openai_chat_completions`,
  `openai_embeddings`, ...).
- `hardware`: verified hardware classes.

A deployment is rejected with HTTP 422 when the runtime does not support the
model task, the version artifact format, or a declared deployment capability's
protocol. `task` requirements also constrain deployment capabilities
(`text-generation` requires `chat`; `embeddings` requires `embeddings`).

## Compatibility matrix source

`GET /v1/runtimes` exposes the same declarations used by validation, so the
catalogue cannot drift from enforcement. The human-readable matrix is
`docs/architecture/runtime-matrix.md`.

## Extensibility rules

- Do not add a runtime name without a capability declaration and conformance
  test.
- Do not add a task or artifact format that cannot be validated.
- Unknown artifact formats are stored but not routable until a runtime claims
  them.
- Metadata schemas are additive and versioned by documentation, not by
  hardcoding every model architecture.
