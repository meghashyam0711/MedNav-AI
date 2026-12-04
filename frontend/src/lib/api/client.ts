/** Thin fetch wrapper around the MedNav AI backend. */

export const API_BASE_URL: string =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000";

/** An error returned by the backend (or raised while talking to it). */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;

  constructor(message: string, status: number, code = "request_failed", details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

/** Raised when the backend answers with a payload we cannot render. */
export class EnvironmentDataError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "EnvironmentDataError";
  }
}

interface RequestOptions {
  signal?: AbortSignal;
  query?: Record<string, string | number | boolean | undefined>;
}

function buildUrl(path: string, query?: RequestOptions["query"]): string {
  const url = new URL(path.replace(/^\//, ""), `${API_BASE_URL.replace(/\/$/, "")}/`);
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined) {
      url.searchParams.set(key, String(value));
    }
  }
  return url.toString();
}

async function parseError(response: Response): Promise<ApiError> {
  let code = "request_failed";
  let message = `${response.status} ${response.statusText}`;
  let details: unknown;
  try {
    const body = (await response.json()) as Record<string, unknown>;
    code = typeof body.error === "string" ? body.error : code;
    if (typeof body.message === "string") {
      message = body.message;
    } else if (body.detail !== undefined) {
      message = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    }
    details = body.issues ?? body.detail;
  } catch {
    /* non-JSON error body - keep the status line as the message */
  }
  return new ApiError(message, response.status, code, details);
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(buildUrl(path, options.query), {
      signal: options.signal,
      headers: { Accept: "application/json" },
      cache: "no-store",
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    throw new ApiError(
      `Cannot reach the MedNav AI backend at ${API_BASE_URL}. Is it running?`,
      0,
      "network_error",
      error,
    );
  }

  if (!response.ok) {
    throw await parseError(response);
  }
  return (await response.json()) as T;
}

async function send<T>(method: "POST" | "PUT", path: string, body: unknown, options: RequestOptions = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(buildUrl(path, options.query), {
      method,
      signal: options.signal,
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(
      `Cannot reach the MedNav AI backend at ${API_BASE_URL}. Is it running?`,
      0,
      "network_error",
      error,
    );
  }
  if (!response.ok) {
    throw await parseError(response);
  }
  return (await response.json()) as T;
}

function post<T>(path: string, body: unknown, options: RequestOptions = {}): Promise<T> {
  return send<T>("POST", path, body, options);
}

function put<T>(path: string, body: unknown, options: RequestOptions = {}): Promise<T> {
  return send<T>("PUT", path, body, options);
}

/** WebSocket URL on the same host as the REST API. */
export function websocketUrl(path: string): string {
  const base = new URL(API_BASE_URL);
  base.protocol = base.protocol === "https:" ? "wss:" : "ws:";
  base.pathname = path;
  return base.toString();
}

export const apiClient = { request, post, put };
