export class ApiError extends Error {
  status: number;
  code: string;
  requestId: string | null;
  details?: unknown;

  constructor(message: string, status: number, code = "REQUEST_FAILED", requestId: string | null = null, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.details = details;
  }
}

type ApiErrorBody = {
  error?: { code?: string; message?: string; request_id?: string | null; details?: unknown };
  detail?: string | Array<{ msg?: string; loc?: unknown[] }>;
};

function errorMessage(body: ApiErrorBody | null, fallback: string): string {
  if (body?.error?.message) return body.error.message;
  if (typeof body?.detail === "string") return body.detail;
  if (Array.isArray(body?.detail)) {
    return body.detail.map((item) => item.msg ?? "Invalid value").join("; ");
  }
  return fallback;
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  headers.set("Accept", "application/json");

  const response = await fetch(`/api/control${path}`, { ...init, headers, cache: "no-store" });
  if (response.status === 204) return undefined as T;

  const text = await response.text();
  let body: unknown = null;
  if (text) {
    try { body = JSON.parse(text); } catch { body = null; }
  }

  if (!response.ok) {
    const parsed = (body ?? {}) as ApiErrorBody;
    throw new ApiError(
      errorMessage(parsed, `Request failed with status ${response.status}`),
      response.status,
      parsed.error?.code ?? "REQUEST_FAILED",
      parsed.error?.request_id ?? response.headers.get("x-request-id"),
      parsed.error?.details ?? parsed.detail,
    );
  }
  return body as T;
}

export function apiQuery<T>(path: string): () => Promise<T> {
  return () => apiFetch<T>(path);
}

export function errorMessageOf(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "An unexpected error occurred";
}
