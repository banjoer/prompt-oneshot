import type {
  ApiProblem,
  AuditResponse,
  AuthMe,
  CommandView,
  CollectorsResponse,
  DeviceDetail,
  DeviceSummary,
  DryRun,
  ForwardDeclaration,
  ForwardView,
  LabState,
  ListenerView,
  StatusView,
} from "./contracts";

const BASE = "/api/v1";
let csrfToken = "";

export function setCsrfToken(token: string): void {
  csrfToken = token;
}

export function getCsrfToken(): string {
  return csrfToken;
}

export class ApiError extends Error {
  status: number;
  code: string;
  detail: string;
  problem: ApiProblem | null;

  constructor(status: number, problem: ApiProblem | null, fallback: string) {
    super(problem?.detail || fallback);
    this.name = "ApiError";
    this.status = status;
    this.code = problem?.code || "internal_error";
    this.detail = problem?.detail || fallback;
    this.problem = problem;
  }
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  signal?: AbortSignal;
  silent401?: boolean;
  idempotencyKey?: string;
}

function idempotencyKey(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `idem-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method || "GET";
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET" && csrfToken) headers["X-CSRF-Token"] = csrfToken;
  if (method !== "GET") {
    headers["Idempotency-Key"] = options.idempotencyKey || idempotencyKey();
  }
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, {
      method,
      headers,
      credentials: "same-origin",
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    });
  } catch (error) {
    if ((error as Error).name === "AbortError") throw error;
    throw new ApiError(0, null, "Cannot reach the Homelab Atlas service");
  }
  if (response.status === 204) return undefined as T;
  const contentType = response.headers.get("content-type") || "";
  let payload: unknown = null;
  if (contentType.includes("json")) {
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
  }
  if (!response.ok) {
    const problem = (payload as ApiProblem) || null;
    if (response.status === 401 && !options.silent401) {
      window.dispatchEvent(new Event("atlas:unauthorized"));
    }
    throw new ApiError(response.status, problem, response.statusText || "Request failed");
  }
  return payload as T;
}

// ---------------------------------------------------------------------------
// auth
// ---------------------------------------------------------------------------
export async function fetchMe(): Promise<AuthMe | null> {
  try {
    return await request<AuthMe>("/auth/me", { silent401: true });
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}

export async function login(username: string, password: string): Promise<AuthMe> {
  return request<AuthMe>("/auth/login", {
    method: "POST",
    body: { username, password },
    silent401: true,
  });
}

export async function logout(): Promise<void> {
  await request<void>("/auth/logout", { method: "POST" });
}

// ---------------------------------------------------------------------------
// reads
// ---------------------------------------------------------------------------
export interface DeviceFilters {
  q?: string;
  state?: string;
  segment?: string;
  kind?: string;
  sort?: string;
  limit?: number;
  cursor?: string | null;
}

export async function fetchDevices(
  filters: DeviceFilters = {},
): Promise<{ items: DeviceSummary[]; nextCursor: string | null; total: number }> {
  const params = new URLSearchParams();
  if (filters.q) params.set("q", filters.q);
  if (filters.state) params.set("state", filters.state);
  if (filters.segment) params.set("segment", filters.segment);
  if (filters.kind) params.set("kind", filters.kind);
  if (filters.sort) params.set("sort", filters.sort);
  params.set("limit", String(filters.limit ?? 200));
  if (filters.cursor) params.set("cursor", filters.cursor);
  return request(`/devices?${params.toString()}`);
}

export async function fetchAllDevices(): Promise<DeviceSummary[]> {
  const data = await fetchDevices({ limit: 200, sort: "name" });
  return data.items;
}

export async function fetchDevice(id: string): Promise<DeviceDetail> {
  return request(`/devices/${encodeURIComponent(id)}`);
}

export async function fetchStatus(): Promise<StatusView> {
  return request("/status");
}

export async function fetchForwards(deviceId?: string): Promise<{
  items: ForwardView[];
  unknownListeners: ListenerView[];
}> {
  const params = new URLSearchParams();
  if (deviceId) params.set("deviceId", deviceId);
  const suffix = params.toString() ? `?${params.toString()}` : "";
  return request(`/forwards${suffix}`);
}

export async function fetchForward(id: string) {
  return request(`/forwards/${encodeURIComponent(id)}`);
}

export async function fetchCollectors(): Promise<CollectorsResponse> {
  return request("/collectors");
}

export async function fetchAudit(params: {
  limit?: number;
  cursor?: string | null;
  entity?: string;
  action?: string;
}): Promise<AuditResponse> {
  const search = new URLSearchParams();
  search.set("limit", String(params.limit ?? 50));
  if (params.cursor) search.set("cursor", params.cursor);
  if (params.entity) search.set("entity", params.entity);
  if (params.action) search.set("action", params.action);
  return request(`/audit?${search.toString()}`);
}

export async function fetchLabState(): Promise<LabState> {
  return request("/lab/state");
}

// ---------------------------------------------------------------------------
// mutations
// ---------------------------------------------------------------------------
export async function patchDevice(
  id: string,
  patch: { name?: string; ignored?: boolean },
): Promise<{ commandId: string }> {
  return request(`/devices/${encodeURIComponent(id)}`, { method: "PATCH", body: patch });
}

export async function mergeDevice(
  targetId: string,
  sourceId: string,
): Promise<{ commandId: string }> {
  return request(`/devices/${encodeURIComponent(targetId)}/merge`, {
    method: "POST",
    body: { sourceId },
  });
}

export async function splitDevice(
  sourceId: string,
  body: { interfaceId: string; name: string; kind?: string },
): Promise<{ commandId: string }> {
  return request(`/devices/${encodeURIComponent(sourceId)}/split`, { method: "POST", body });
}

export async function dryRun(declaration: ForwardDeclaration): Promise<DryRun> {
  return request("/forwards/dry-run", { method: "POST", body: declaration });
}

export async function createForward(
  declaration: ForwardDeclaration,
): Promise<{ commandId: string }> {
  return request("/forwards", { method: "POST", body: declaration });
}

export async function verifyForward(id: string): Promise<{ commandId: string }> {
  return request(`/forwards/${encodeURIComponent(id)}/verify`, { method: "POST" });
}

export async function disableForward(id: string): Promise<{ commandId: string }> {
  return request(`/forwards/${encodeURIComponent(id)}/disable`, { method: "POST" });
}

export async function deleteForward(id: string): Promise<{ commandId: string }> {
  return request(`/forwards/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export async function labScan(): Promise<{ commandId: string }> {
  return request("/lab/scan", { method: "POST" });
}

export async function labAgent(): Promise<{ commandId: string }> {
  return request("/lab/agent", { method: "POST" });
}

export async function labListener(body: {
  action: "attach" | "detach";
  bindAddr: string;
  port: number;
  sshUser?: string;
  sessionId?: string;
  sourceIp?: string;
  pid?: number;
}): Promise<{ commandId: string }> {
  return request("/lab/listener", { method: "POST", body });
}

export async function labClock(body: {
  advanceSeconds?: number;
  reset?: boolean;
}): Promise<{ commandId: string }> {
  return request("/lab/clock", { method: "POST", body });
}

export async function fetchCommand(id: string): Promise<CommandView> {
  return request(`/commands/${encodeURIComponent(id)}`);
}

export async function runCommand(
  commandId: string,
  onUpdate?: (command: CommandView) => void,
  signal?: AbortSignal,
): Promise<CommandView> {
  const deadline = Date.now() + 45_000;
  let delay = 250;
  for (;;) {
    const command = await fetchCommand(commandId);
    onUpdate?.(command);
    if (command.status === "applied" || command.status === "failed") return command;
    if (Date.now() > deadline) {
      throw new Error("Command is still running. Check the Lab page for queue state.");
    }
    await new Promise<void>((resolve, reject) => {
      const timer = window.setTimeout(resolve, delay);
      signal?.addEventListener(
        "abort",
        () => {
          window.clearTimeout(timer);
          reject(new DOMException("Aborted", "AbortError"));
        },
        { once: true },
      );
    });
    delay = Math.min(1200, delay + 100);
  }
}

export function commandProblem(command: CommandView): string {
  return command.problem?.detail || command.problem?.title || "The command failed";
}
