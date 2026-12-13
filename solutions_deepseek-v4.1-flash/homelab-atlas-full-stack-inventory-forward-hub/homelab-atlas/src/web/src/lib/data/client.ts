import type {
  AuditResponse,
  AuthMe,
  CollectorsResponse,
  Command,
  DeviceDetail,
  DeviceList,
  DryRun,
  ForwardDetailResponse,
  ForwardsResponse,
  LabState,
  LoginResponse,
  Problem,
} from "./contracts";

const API = "/api/v1";

export class ApiError extends Error {
  status: number;
  code: string;
  problem: Problem;

  constructor(status: number, problem: Problem) {
    super(problem.detail || problem.title || `Request failed (${status})`);
    this.name = "ApiError";
    this.status = status;
    this.code = problem.code || "internal_error";
    this.problem = problem;
  }
}

let csrfToken = "";

export function setCsrfToken(value: string | null | undefined): void {
  csrfToken = value || "";
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (csrfToken && (init.method || "GET").toUpperCase() !== "GET") {
    headers.set("X-CSRF-Token", csrfToken);
  }
  let response: Response;
  try {
    response = await fetch(`${API}${path}`, {
      ...init,
      headers,
      credentials: "same-origin",
    });
  } catch {
    throw new ApiError(0, {
      code: "network_error",
      detail: "Cannot reach the hub. Is it still running?",
      status: 0,
    });
  }
  if (response.status === 204) {
    return undefined as T;
  }
  const text = await response.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = null;
    }
  }
  if (!response.ok) {
    const problem =
      body && typeof body === "object" && "code" in (body as object)
        ? (body as Problem)
        : { code: "internal_error", detail: `Request failed (${response.status})` };
    throw new ApiError(response.status, problem);
  }
  return body as T;
}

function query(params: Record<string, string | number | boolean | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export interface DeviceFilters {
  q?: string;
  state?: string;
  segment?: string;
  kind?: string;
  sort?: string;
  limit?: number;
  cursor?: string;
}

export const api = {
  async health(): Promise<{ status: string; version: string }> {
    return request("/health");
  },

  async login(password: string): Promise<LoginResponse> {
    const result = await request<LoginResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ password }),
    });
    setCsrfToken(result.csrfToken);
    return result;
  },

  async logout(): Promise<void> {
    await request<void>("/auth/logout", { method: "POST" });
    setCsrfToken("");
  },

  async me(): Promise<AuthMe> {
    return request<AuthMe>("/auth/me");
  },

  async status() {
    return request<import("./contracts").StatusResponse>("/status");
  },

  async devices(filters: DeviceFilters = {}): Promise<DeviceList> {
    return request(`/devices${query(filters as Record<string, string | number | undefined>)}`);
  },

  async device(id: string): Promise<DeviceDetail> {
    return request(`/devices/${encodeURIComponent(id)}`);
  },

  async patchDevice(
    id: string,
    body: { name?: string; ignored?: boolean },
    idempotencyKey?: string,
  ): Promise<{ commandId: string }> {
    return request(`/devices/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
      headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
    });
  },

  async mergeDevice(targetId: string, sourceId: string): Promise<{ commandId: string }> {
    return request(`/devices/${encodeURIComponent(targetId)}/merge`, {
      method: "POST",
      body: JSON.stringify({ sourceId }),
    });
  },

  async splitDevice(
    sourceId: string,
    body: { interfaceId: string; name: string; kind?: string },
  ): Promise<{ commandId: string }> {
    return request(`/devices/${encodeURIComponent(sourceId)}/split`, {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  async forwards(deviceId?: string): Promise<ForwardsResponse> {
    return request(`/forwards${query({ deviceId })}`);
  },

  async forward(id: string): Promise<ForwardDetailResponse> {
    return request(`/forwards/${encodeURIComponent(id)}`);
  },

  async dryRun(body: Record<string, unknown>): Promise<DryRun> {
    return request("/forwards/dry-run", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  async createForward(
    body: Record<string, unknown>,
    idempotencyKey?: string,
  ): Promise<{ commandId: string }> {
    return request("/forwards", {
      method: "POST",
      body: JSON.stringify(body),
      headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
    });
  },

  async verifyForward(id: string): Promise<{ commandId: string }> {
    return request(`/forwards/${encodeURIComponent(id)}/verify`, { method: "POST" });
  },

  async disableForward(id: string): Promise<{ commandId: string }> {
    return request(`/forwards/${encodeURIComponent(id)}/disable`, { method: "POST" });
  },

  async deleteForward(id: string): Promise<{ commandId: string }> {
    return request(`/forwards/${encodeURIComponent(id)}`, { method: "DELETE" });
  },

  async collectors(): Promise<CollectorsResponse> {
    return request("/collectors");
  },

  async audit(params: {
    entity?: string;
    action?: string;
    limit?: number;
    cursor?: string;
  } = {}): Promise<AuditResponse> {
    return request(`/audit${query(params)}`);
  },

  async command(id: string): Promise<Command> {
    return request(`/commands/${encodeURIComponent(id)}`);
  },

  async labState(): Promise<LabState> {
    return request("/lab/state");
  },

  async labScan(): Promise<{ commandId: string }> {
    return request("/lab/scan", { method: "POST", body: "{}" });
  },

  async labAgent(): Promise<{ commandId: string }> {
    return request("/lab/agent", { method: "POST", body: "{}" });
  },

  async labListener(body: Record<string, unknown>): Promise<{ commandId: string }> {
    return request("/lab/listener", { method: "POST", body: JSON.stringify(body) });
  },

  async labClock(body: { advanceSeconds?: number; reset?: boolean }): Promise<{ commandId: string }> {
    return request("/lab/clock", { method: "POST", body: JSON.stringify(body) });
  },
};
