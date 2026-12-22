# Cloud and infrastructure provider matrix

Providers are not interchangeable until the same lifecycle and cleanup
contract is verified. No paid infrastructure is provisioned by tests.

| Provider | Compute | Storage | Registry | Status |
|---|---|---|---|---|
| Local Docker / Compose | Containers on the development host | PostgreSQL, SeaweedFS S3 | Local images | Available for development |
| AWS | EC2/EKS planned | S3 backend implemented, live AWS unverified | ECR planned | Storage implemented; compute planned (M21-M22) |
| GCP | GCE/GKE planned | GCS planned | Artifact Registry planned | Planned (M42) |
| Azure | VM/AKS planned | Blob planned | ACR planned | Planned (M43) |
| RunPod / Lambda / Vast | Evaluation only | — | — | Candidate (M43) |
| Private Kubernetes | Kind/k3d local verification | Cluster storage | Cluster registry | Planned (M23) |

## Provider contract requirements

- Discover regions and instance types without hardcoded catalogues where APIs
  exist.
- Validate credentials without storing long-lived plaintext secrets.
- Provision and reconcile idempotently with durable operation records.
- Never hold a database transaction open during remote provisioning.
- Terminate or safely orphan resources with explicit operator visibility.
- Estimate cost separately from provider-confirmed billing.
- Require explicit approval before any charge-bearing action.
