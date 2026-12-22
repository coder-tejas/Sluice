# Security threat model

## Assets

- Model artifacts and their integrity.
- API keys, internal tokens, cloud credentials, and runtime secrets.
- Usage records and tenant attribution.
- Control-plane availability and routing integrity.
- Host and cluster resources used by inference/training workloads.

## Trust boundaries

| Boundary | Current control | Residual risk |
|---|---|---|
| Public client → router | Bearer API keys verified through control plane with TTL cache | No per-key rate limit yet; P2/M25 |
| Router → control plane | `X-Internal-Token`, constant-time compare | Shared static token in local dev; production secret management planned |
| Control plane → artifact URI | URI stored only; no download in control plane | Artifact fetching not implemented yet (M14) |
| Control plane → runtime worker | Endpoint validation rejects credentials/query/fragment; redirects disabled | Worker itself is operator-managed and trusted in P0 |
| Runtime → model artifact | Format declarations only; no execution | Untrusted model execution remains in worker boundary |
| Operator → deployment API | Management API currently unauthenticated in local dev | Must not be public; auth/tenancy M39 |

## Explicit non-goals in current code

- Running uploaded models or arbitrary training code in the control plane.
- Deserializing pickle/joblib/PyTorch artifacts in the control plane.
- Exposing the Docker socket to model workloads.
- Claiming hostile multi-tenant isolation from ordinary containers.

## Required controls before hosted multi-tenancy

- Project-scoped authorization and API keys.
- Per-tenant quotas and bounded queues.
- Isolated worker namespaces with non-root, read-only filesystems and no
  privileged capabilities.
- Scoped, short-lived cloud credentials.
- Artifact checksum verification and signed download URLs.
- Audit logging for lifecycle and credential actions.
- Network policies and SSRF egress restrictions.
- Dependency and container image scanning.

## Secrets handling

No secrets in git, logs, metric labels, prompts, responses, or usage records.
Local development uses placeholder tokens only. Production credentials belong
in a managed secret store and are never returned by the API.
