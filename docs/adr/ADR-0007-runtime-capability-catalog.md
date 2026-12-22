# ADR-0007: Runtime capability catalogue

## Context

Runtime names were hardcoded in request/deployment schemas and the router
assumed llama.cpp-specific behavior. Adding runtimes without a single
capability source would let the catalogue, validation, and documentation drift.

## Decision

`RuntimeAdapter` exposes a `RuntimeCapabilities` value object containing tasks,
artifact formats, inference protocols, and verified hardware. A
`GET /v1/runtimes` endpoint exposes the same declarations used by deployment
validation.

Runtime support is staged: a runtime is Available only after an adapter and
conformance tests exist. Candidate names in documentation are not support
claims. The router continues to use deployment-level `chat`/`embeddings`
capabilities for operation selection; runtimes declare protocols that those
capabilities map to.

## Consequences

- One source of truth for runtime support.
- Adding a runtime requires a capability declaration, compatibility tests, and
  honest status updates.
- GPU support is declared only after real GPU validation.
- Provider-specific scheduling is not part of this contract; it will be a
  separate provider/scheduler interface (ADR planned with M20).
