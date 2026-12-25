import { apiFetch } from "@/lib/api/client";
import type { Artifact, ArtifactUpload } from "@/lib/types";

export type UploadPhase = "hashing" | "preparing" | "uploading" | "verifying" | "complete" | "failed" | "cancelled";
export type UploadProgress = {
  phase: UploadPhase;
  percent: number;
  detail: string;
  artifactId?: number;
  uploadId?: string;
  error?: string;
};

type FileSpec = { file: File; path: string; sha256: string; size: number };
type Limits = { multipartThresholdBytes: number; partSizeBytes: number; quotaBytes: number };

async function loadLimits(): Promise<Limits> {
  const response = await fetch("/api/dashboard/config", { cache: "no-store" });
  if (!response.ok) throw new Error("Could not load upload configuration");
  const data = await response.json() as { artifact: Limits };
  return data.artifact;
}

export function inferFormat(files: File[]): string {
  if (files.length === 1) {
    const extension = files[0].name.split(".").pop()?.toLowerCase() ?? "";
    if (extension) return extension === "bin" ? "binary" : extension;
  }
  return "bundle";
}

export async function hashFile(file: File, onProgress: (fraction: number) => void, signal: AbortSignal): Promise<string> {
  const { createSHA256 } = await import("hash-wasm");
  const hasher = await createSHA256();
  hasher.init();
  const chunkSize = 8 * 1024 * 1024;
  let offset = 0;
  while (offset < file.size) {
    if (signal.aborted) throw new DOMException("Upload cancelled", "AbortError");
    const end = Math.min(offset + chunkSize, file.size);
    const buffer = await file.slice(offset, end).arrayBuffer();
    hasher.update(new Uint8Array(buffer));
    offset = end;
    onProgress(file.size ? offset / file.size : 1);
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
  return hasher.digest("hex");
}

function putPart(url: string, blob: Blob, onProgress: (loaded: number) => void, signal: AbortSignal): Promise<string> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const abort = () => xhr.abort();
    signal.addEventListener("abort", abort, { once: true });
    xhr.open("PUT", url);
    xhr.upload.onprogress = (event) => onProgress(event.loaded);
    xhr.onerror = () => reject(new Error("Direct upload failed. Check object-storage CORS configuration."));
    xhr.onabort = () => reject(new DOMException("Upload cancelled", "AbortError"));
    xhr.onload = () => {
      signal.removeEventListener("abort", abort);
      if (xhr.status < 200 || xhr.status >= 300) { reject(new Error(`Object storage rejected the upload (${xhr.status}).`)); return; }
      resolve(xhr.getResponseHeader("ETag") ?? "");
    };
    xhr.send(blob);
  });
}

export async function uploadArtifact(files: File[], name: string, onProgress: (progress: UploadProgress) => void, signal: AbortSignal): Promise<Artifact> {
  const limits = await loadLimits();
  const totalSize = files.reduce((sum, file) => sum + file.size, 0);
  if (totalSize > limits.quotaBytes) throw new Error("Selected files exceed the configured artifact quota");
  const specs: FileSpec[] = [];
  let hashedBytes = 0;
  for (const file of files) {
    const sha256 = await hashFile(file, (fraction) => {
      onProgress({ phase: "hashing", percent: Math.round(((hashedBytes + file.size * fraction) / Math.max(totalSize, 1)) * 25), detail: `Hashing ${file.name}` });
    }, signal);
    hashedBytes += file.size;
    specs.push({ file, path: files.length === 1 ? file.name : file.name.replace(/^.*[\\/]/, ""), sha256, size: file.size });
  }
  if (signal.aborted) throw new DOMException("Upload cancelled", "AbortError");
  onProgress({ phase: "preparing", percent: 26, detail: "Creating upload session" });

  const multipart = specs.length === 1 && specs[0].size > limits.multipartThresholdBytes;
  const body = {
    name,
    artifact_format: inferFormat(files),
    ...(specs.length === 1 ? { size_bytes: specs[0].size, sha256: specs[0].sha256 } : { files: specs.map(({ path, size, sha256 }) => ({ path, size_bytes: size, sha256 })) }),
    multipart,
  };
  let session: ArtifactUpload | null = null;
  try {
    session = await apiFetch<ArtifactUpload>("/v1/artifacts/uploads", { method: "POST", body: JSON.stringify(body) });
    onProgress({ phase: "uploading", percent: 30, detail: multipart ? "Uploading parts directly to object storage" : "Uploading directly to object storage", uploadId: session.upload_id, artifactId: session.artifact_id });

    let uploaded = 0;
    let completedParts: Array<{ part_number: number; etag: string }> = [];
    if (multipart) {
      const partUrls = session.files[0]?.parts ?? [];
      const uploadedParts: Array<{ part_number: number; etag: string }> = [];
      for (let index = 0; index < partUrls.length; index += 1) {
        const part = partUrls[index] as { part_number: number; url: string };
        const start = index * limits.partSizeBytes;
        const blob = specs[0].file.slice(start, Math.min(start + limits.partSizeBytes, specs[0].size));
        const etag = await putPart(part.url, blob, (loaded) => {
          onProgress({ phase: "uploading", percent: 30 + Math.round(((uploaded + loaded) / totalSize) * 55), detail: `Uploading part ${index + 1} of ${partUrls.length}`, uploadId: session!.upload_id, artifactId: session!.artifact_id });
        }, signal);
        if (!etag) throw new Error("Object storage did not expose an ETag. Configure the bucket CORS ExposeHeaders policy.");
        uploadedParts.push({ part_number: part.part_number, etag });
        uploaded += blob.size;
      }
      completedParts = uploadedParts;
    } else {
      for (const [index, authorized] of session.files.entries()) {
        if (!authorized.url) throw new Error("Upload URL was not issued");
        await putPart(authorized.url, specs[index].file, (loaded) => {
          onProgress({ phase: "uploading", percent: 30 + Math.round(((uploaded + loaded) / totalSize) * 55), detail: `Uploading ${specs[index].path}`, uploadId: session!.upload_id, artifactId: session!.artifact_id });
        }, signal);
        uploaded += specs[index].size;
      }
    }

    onProgress({ phase: "verifying", percent: 90, detail: "Server is verifying SHA-256 and size", uploadId: session.upload_id, artifactId: session.artifact_id });
    const artifact = await apiFetch<Artifact>(`/v1/artifacts/uploads/${session.upload_id}/complete`, { method: "POST", body: JSON.stringify(multipart ? { parts: completedParts } : {}) });
    onProgress({ phase: "complete", percent: 100, detail: "Artifact verified and ready", uploadId: session.upload_id, artifactId: artifact.id });
    return artifact;
  } catch (error) {
    if (session) {
      try { await apiFetch<void>(`/v1/artifacts/uploads/${session.upload_id}`, { method: "DELETE" }); } catch { /* best-effort abort */ }
    }
    const aborted = error instanceof DOMException && error.name === "AbortError";
    onProgress({ phase: aborted ? "cancelled" : "failed", percent: 0, detail: aborted ? "Upload cancelled and session aborted" : "Upload failed", uploadId: session?.upload_id, artifactId: session?.artifact_id, error: error instanceof Error ? error.message : "Upload failed" });
    throw error;
  }
}
