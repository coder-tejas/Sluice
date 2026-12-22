# AWS S3 configuration

S3 is the intended production artifact backend. Do not create paid AWS
resources or run Terraform without explicit approval.

## Required IAM permissions (least privilege)

For the artifact bucket and prefix used by Sluice:

- `s3:PutObject`, `s3:GetObject`, `s3:DeleteObject` on
  `arn:aws:s3:::BUCKET/artifacts/*`
- `s3:AbortMultipartUpload`, `s3:ListMultipartUploadParts` on the same prefix
- `s3:ListBucket` on the bucket, restricted by prefix if policy permits

The control plane does not need bucket administration, public ACLs, or access
to unrelated buckets.

## Environment

```bash
SLUICE_ARTIFACT_BACKEND=s3
SLUICE_ARTIFACT_BUCKET=your-private-bucket
SLUICE_ARTIFACT_S3_REGION=us-east-1
# Omit endpoint overrides for AWS S3.
# SLUICE_ARTIFACT_S3_ENDPOINT=
# SLUICE_ARTIFACT_S3_PUBLIC_ENDPOINT=
# Prefer role credentials; these are for constrained local/testing setups only.
# SLUICE_ARTIFACT_S3_ACCESS_KEY=
# SLUICE_ARTIFACT_S3_SECRET_KEY=
```

The bucket must remain private. Configure default encryption, public access
block, versioning/object lock, lifecycle rules, and access logging outside
Sluice. Presigned URLs use the public S3 endpoint; no permanent object URL is
returned.

## Verification status

The boto3 S3 backend is exercised against a local S3-compatible server. It has
not been run against live AWS in this environment. Validate bucket policy,
presigned URL expiry, multipart completion, and region behaviour against AWS
before claiming production support.
