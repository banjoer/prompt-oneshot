import type { Problem } from "./contracts";

let csrfToken: string | null = null;
let unauthorisedHandler: (() => void) | null = null;

export function setCsrfToken(token: string | null) {
  csrfToken = token;
}

export function getCsrfToken(): string | null {
  return csrfToken;
}

export function onUnauthorised(handler: (() => void) | null) {
  unauthorisedHandler = handler;
}

export class ApiError extends Error {
  status: number;
  code: string;
  problem: Problem | null;

  constructor(status: number, code: string, detail: string, problem: Problem | null) {
    super(detail);
    this.status = status;
    this.code = code;
    this.problem = problem;
  }
}

const BASE = "/api/v1";

type Options = {
  method?: string;
  body?: unknown;
  idempotencyKey?: string;
  signal?: AbortSignal;
};

async function request<T>(path: string, options: Options = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const method = options.method ?? "GET";
  let body: string | undefined;
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }
  if (method !== "GET" && method !== "HEAD" && csrfToken) {
    headers["X-CSRF-Token"] = csrfToken;
  }
  if (options.idempotencyKey) {
    headers["Idempotency-Key"] = options.idempotencyKey;
  }
  let response: Response;
  try {
    response = await fetch(BASE + path, {
      method,
      headers,
      body,
      credentials: "same-origin",
      signal: options.signal,
    });
  } catch (err) {
    throw new ApiError(0, "network_error", "The hub could not be reached.", null);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  const text = await response.text();
  let payload: unknown = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = null;
    }
  }
  if (!response.ok) {
    const problem = payload as Problem | null;
    const code = problem?.code ?? "internal_error";
    const detail = problem?.detail ?? `Request failed with status ${response.status}.`;
    if (response.status === 401 && unauthorisedHandler) {
      csrfToken = null;
      unauthorisedHandler();
    }
    throw new ApiError(response.status, code, detail, problem);
  }
  return payload as T;
}

export const api = {
  get: <T>(path: string, signal?: AbortSignal) => request<T>(path, { signal }),
  post: <T>(path: string, body?: unknown, idempotencyKey?: string) =>
    request<T>(path, { method: "POST", body, idempotencyKey }),
  patch: <T>(path: string, body?: unknown, idempotencyKey?: string) =>
    request<T>(path, { method: "PATCH", body, idempotencyKey }),
  delete: <T>(path: string, idempotencyKey?: string) =>
    request<T>(path, { method: "DELETE", idempotencyKey }),
};

export function describeError(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "Something went wrong.";
}

export function errorCode(error: unknown): string | null {
  return error instanceof ApiError ? error.code : null;
}
