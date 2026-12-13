import type { CommandView, ProblemBody } from "./contracts";

let csrfToken: string | null = null;

export const UNAUTHORIZED_EVENT = "atlas:unauthorized";

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

export function getCsrfToken(): string | null {
  return csrfToken;
}

export class ProblemError extends Error {
  status: number;
  problem: ProblemBody;

  constructor(status: number, problem: ProblemBody) {
    super(problem.detail || problem.title || "Request failed");
    this.name = "ProblemError";
    this.status = status;
    this.problem = problem;
  }
}

export function isProblemError(error: unknown): error is ProblemError {
  return error instanceof ProblemError;
}

function isAuthPath(path: string): boolean {
  return path.startsWith("/auth/");
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || "GET").toUpperCase();
  const headers = new Headers(init.headers || {});
  headers.set("Accept", "application/json");
  if (init.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (method !== "GET" && method !== "HEAD" && csrfToken) {
    headers.set("X-CSRF-Token", csrfToken);
  }
  const response = await fetch(`/api/v1${path}`, {
    ...init,
    method,
    headers,
    credentials: "same-origin",
  });
  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("json")
    ? await response.json().catch(() => null)
    : await response.text().catch(() => null);
  if (!response.ok) {
    const problem: ProblemBody =
      payload && typeof payload === "object"
        ? (payload as ProblemBody)
        : {
            title: "Request failed",
            status: response.status,
            code: "internal_error",
            detail: `Unexpected ${response.status} response.`,
          };
    if (response.status === 401 && !isAuthPath(path)) {
      window.dispatchEvent(new CustomEvent(UNAUTHORIZED_EVENT));
    }
    throw new ProblemError(response.status, problem);
  }
  return payload as T;
}

export const api = {
  get<T>(path: string): Promise<T> {
    return request<T>(path);
  },
  post<T>(path: string, body?: unknown): Promise<T> {
    return request<T>(path, {
      method: "POST",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  },
  patch<T>(path: string, body: unknown): Promise<T> {
    return request<T>(path, { method: "PATCH", body: JSON.stringify(body) });
  },
  delete<T>(path: string): Promise<T> {
    return request<T>(path, { method: "DELETE" });
  },
};

export async function waitForCommand(
  commandId: string,
  onUpdate?: (command: CommandView) => void,
  timeoutMs = 30000,
): Promise<CommandView> {
  const started = Date.now();
  for (;;) {
    const command = await api.get<CommandView>(`/commands/${commandId}`);
    onUpdate?.(command);
    if (command.status === "applied" || command.status === "failed") {
      return command;
    }
    if (Date.now() - started > timeoutMs) {
      throw new Error("The command is still running. Refresh to check its state.");
    }
    await new Promise((resolve) => window.setTimeout(resolve, 350));
  }
}

export function commandErrorMessage(command: CommandView): string {
  if (command.problem?.detail) return command.problem.detail;
  return "The command did not apply. Check Audit and the Lab command log.";
}
