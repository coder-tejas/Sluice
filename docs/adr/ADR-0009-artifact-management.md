# ADR-0009: Secure artifact management

## Context

Model versions referenced arbitrary URIs. There was no upload workflow,
integrity verification, manifest, quota, or deletion protection. Running
arbitrary model bytes demands treating artifacts as untrusted data while
keeping the control plane out of the data path.

## Decision

1. **Provider-independent storage.** `ArtifactStore` defines presigned upload
   (single and multipart), presigned download, verification, existence, and
   deletion. S3 is the production backend; a deterministic local backend is
   used for contract tests. The same S3 implementation works with
   S3-compatible servers.
2. **Direct, scoped uploads.** Clients request an upload session, receive
   short-lived presigned URLs, upload directly to object storage, then complete
   the session. Bytes never traverse FastAPI.
3. **Durable lifecycle.** Artifacts move through pending, uploading, verifying,
   ready, failed, and deleting. Upload sessions are separate rows with
   expiration, multipart IDs, and abort states.
4. **Integrity is mandatory for managed artifacts.** Completion streams stored
   bytes, computes SHA-256, and checks size. ETags are never treated as
   checksums. The artifact is ready only after verification.
5. **Manifests support bundles.** Single files and multi-file bundles share a
   manifest of relative paths, sizes, checksums, and object keys. Path
   traversal and duplicate paths are rejected.
6. **Registry integration is explicit.** `model_versions.artifact_id` links a
   managed, ready artifact to an immutable version. External URI versions
   remain supported and are marked by `artifact_id = NULL`. Managed artifacts
   cannot be deleted while referenced.
7. **Quotas are reserved under a PostgreSQL advisory lock** so concurrent
   session creation cannot trivially bypass configured limits.
8. **The control plane never deserializes artifacts.** No pickle, joblib, or
   Torch load occurs in the API.

## Consequences

- Object storage becomes a required dependency for managed artifacts.
- Presigned URLs are bearer credentials for their lifetime; they are never
  logged or made permanent.
- Verification is a full read and has measurable cost; it is bounded by
  concurrency, size, and timeout settings.
- An object can be overwritten only within its private random prefix and
  presigned window; post-verification overwrite protection requires bucket
  versioning/object lock and is documented as a limitation.
- AWS S3 compatibility is implemented but unverified against real AWS until
  credentials and explicit approval are available.
