# Runtime compatibility matrix

Only runtimes with an implemented adapter and conformance tests are listed as
supported. Candidate runtimes are not support claims.

| Runtime | Adapter | Tasks | Artifact formats | Protocols | Hardware | Status |
|---|---|---|---|---|---|---|
| llama.cpp (`llama_cpp_external`) | Implemented | `text-generation`, `embeddings` | `gguf` | OpenAI chat completions, OpenAI embeddings | CPU verified | Available |
| vLLM | Not implemented | — | — | — | — | Planned (M15) |
| ONNX Runtime | Not implemented | — | — | — | — | Planned (M16) |
| Scikit-learn | Not implemented | — | — | — | — | Planned (M17) |
| Custom container | Not implemented | — | — | — | — | Planned (M18) |
| SGLang | Not implemented | — | — | — | — | Planned (M31) |
| TensorRT-LLM | Not implemented | — | — | — | — | Planned (M31) |
| AirLLM | Not implemented | — | — | — | — | Candidate, not evaluated |
| Hugging Face Transformers | Not implemented | — | — | — | — | Candidate, not evaluated |
| NVIDIA Triton | Not implemented | — | — | — | — | Candidate, not evaluated |

## Conformance requirements

A runtime becomes Available only after tests prove:

1. Capability declarations match behavior.
2. Artifact compatibility rejects unsupported formats and tasks.
3. Health/readiness is not fabricated.
4. Start/stop semantics match `manages_processes`.
5. Chat and embedding protocol behaviour, including streaming where supported.
6. Timeouts, cancellation, and resource cleanup.
7. Metrics and usage attribution remain correct.

## Hardware honesty

llama.cpp upstream supports GPU execution, but Sluice has verified CPU only.
GPU declarations are added after real GPU conformance runs.
