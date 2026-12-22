# Artifact management

Managed artifacts are immutable objects verified before they can back a model
version. The control plane records metadata and presigns scoped access; it never
streams model bytes through FastAPI and never deserializes them.

## Lifecycle

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> uploading: upload session authorized
    uploading --> verifying: client completes
    verifying --> ready: SHA-256 and size match
    verifying --> failed: mismatch / storage error
    uploading --> failed: abort or expiry
    ready --> deleting: delete unreferenced
    deleting --> [*]
```

Upload sessions are separate records with an expiry, optional multipart upload
id, and part metadata. Completion is idempotent; concurrent completion is
serialized with a PostgreSQL advisory lock. A control-plane restart fails
artifacts left in `verifying` so they cannot be silently treated as ready.

## Storage contract

`ArtifactStore` supports:

- Presigned single PUT and multipart part URLs.
- Presigned GET with a short expiry.
- Streaming SHA-256/size verification.
- Existence checks and object deletion.

The S3 backend is used with AWS S3 or an S3-compatible server. The local backend
is deterministic and used by store contract tests.

## Manifests

A single-file artifact has one manifest entry. A bundle lists relative paths,
sizes, SHA-256 values, and object keys. Paths must be relative, unique, and free
of traversal segments. Bundles are storage-valid but runtimes may not execute
them; `llama_cpp_external` currently declares no bundle support.

## Worker cache foundation

`ArtifactCache` provides checksum-keyed local storage for future runtimes that
download artifacts. It:

- Deduplicates concurrent downloads per digest with an async lock.
- Writes to a temporary file and verifies SHA-256/size before atomic rename.
- Evicts least-recently-used files to a configured byte limit.
- Rejects digest path injection and removes partial files on failure.

It is not yet wired into llama.cpp, because that worker still consumes a
baked-in model and does not download artifacts through Sluice.

## Registry integration

`model_versions.artifact_id` links a ready managed artifact. The version
inherits format, checksum, and size, and exposes `artifact://<id>` as its URI.
External versions keep `artifact_id = NULL` and their declared URI, preserving
M1–M13 behavior.

Deployment creation rejects:

- An artifact that is not ready.
- A bundle when the runtime does not support bundles.
- A task/format combination the runtime does not claim.

Artifacts referenced by any model version cannot be deleted.

## Security boundaries

- Presigned URLs are bearer credentials for their lifetime and are never
  logged.
- Buckets must be private. No public ACL is set.
- Object keys use a random immutable prefix; manifest paths cannot escape it.
- Verification reads stored bytes; S3 ETags are never treated as SHA-256.
- Quotas and active-session limits are reserved under a database advisory lock.
- AWS S3 credentials are optional only for the local backend; production uses
  scoped credentials from the environment or a secret manager.

## Known limitations

- Post-verification object overwrite protection relies on presigned URL expiry.
  Production should enable bucket versioning or object lock.
- Deduplication is not implemented; identical artifacts can consume storage
  more than once.
- Cleanup of abandoned multipart sessions is exposed through expiry handling
  and abort, but no background janitor runs continuously.
- Server-side encryption policy, lifecycle rules, and cross-region replication
  are deployment responsibilities.
- AWS S3 itself is implemented through boto3 but not verified against live AWS.
