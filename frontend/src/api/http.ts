import type { ErrorBody } from "./contract";

/** A request that failed, with the server's own words. `message` can be shown to the person as it is. */
export class ApiError extends Error {
  override name = "ApiError";
  readonly status: number;
  readonly code: string;
  readonly detail: Record<string, unknown>;

  constructor(status: number, code: string, message: string, detail: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

type QueryValue = string | number | boolean | null | undefined;
/** A list is sent as the same name several times. Empty values are left out. */
type Query = Record<string, QueryValue | readonly QueryValue[]>;

export interface RequestOptions {
  query?: Query;
  body?: unknown;
  signal?: AbortSignal;
  /** The server answers a repeated key with the first result, so sending twice does one thing. */
  idempotencyKey?: string;
}

/** Builds an address under /api. Each part is escaped, because file names and ids go into paths. */
export function apiPath(parts: readonly (string | number)[], query: Query = {}): string {
  const search = new URLSearchParams();
  for (const [key, given] of Object.entries(query)) {
    for (const value of Array.isArray(given) ? (given as readonly QueryValue[]) : [given as QueryValue]) {
      if (value !== null && value !== undefined && value !== "") search.append(key, String(value));
    }
  }
  const path = `/api/${parts.map((part) => encodeURIComponent(part)).join("/")}`;
  return search.size > 0 ? `${path}?${search}` : path;
}

async function request<T>(method: string, parts: readonly (string | number)[], options: RequestOptions = {}): Promise<T> {
  const { query, body, signal, idempotencyKey } = options;
  const headers = new Headers({ accept: "application/json" });
  const init: RequestInit = { method, headers };
  if (signal) init.signal = signal;
  if (idempotencyKey) headers.set("idempotency-key", idempotencyKey);
  if (body instanceof FormData || body instanceof Blob) init.body = body;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    headers.set("content-type", "application/json");
  }

  let response: Response;
  try {
    response = await fetch(apiPath(parts, query), init);
  } catch (cause) {
    if (signal?.aborted) throw cause;
    throw noAnswer();
  }
  if (response.status === 204) return undefined as T;
  if (response.ok) return (await response.json()) as T;
  throw await readError(response);
}

export const noAnswer = () => new ApiError(0, "no_answer", "Dobby did not answer. Check that it is still running, then try again.");

export async function readError(response: Response): Promise<ApiError> {
  try {
    const { error } = (await response.json()) as ErrorBody;
    return new ApiError(response.status, error.code, error.message, error.detail);
  } catch {
    // The proxy in front of the API answers in its own words while the API is starting.
    const starting = response.status >= 502 && response.status <= 504;
    return starting
      ? new ApiError(response.status, "unavailable", "Dobby is not ready yet. Try again in a moment.")
      : new ApiError(response.status, "unexpected", `Dobby gave an answer this page does not understand (${response.status}).`);
  }
}

async function fetchContent(path: string): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path);
  } catch {
    throw noAnswer();
  }
  if (!response.ok) throw await readError(response);
  return response;
}

export const fetchText = async (path: string): Promise<string> => (await fetchContent(path)).text();

/** A file to save, with the name the server gives it. */
export async function fetchFile(path: string): Promise<File> {
  const response = await fetchContent(path);
  return new File([await response.blob()], fileName(response.headers.get("content-disposition") ?? ""));
}

/** Reads `attachment; filename*=utf-8''Fleet%20memo.docx` and the older form in quotation marks. */
export function fileName(disposition: string): string {
  const [, encoded] = /filename\*=utf-8''([^;]+)/i.exec(disposition) ?? [];
  if (encoded) {
    try {
      return decodeURIComponent(encoded);
    } catch {
      // Not encoded as it says. The plain name may still be there.
    }
  }
  return /filename="([^"]+)"/i.exec(disposition)?.[1] ?? "download";
}

/** The only way the web app talks to the server. Path parts are escaped for you. */
export const api = {
  get: <T>(parts: readonly (string | number)[], options?: RequestOptions) => request<T>("GET", parts, options),
  post: <T>(parts: readonly (string | number)[], body?: unknown, options?: RequestOptions) =>
    request<T>("POST", parts, { ...options, body }),
  put: <T>(parts: readonly (string | number)[], body: unknown, options?: RequestOptions) =>
    request<T>("PUT", parts, { ...options, body }),
  patch: <T>(parts: readonly (string | number)[], body: unknown, options?: RequestOptions) =>
    request<T>("PATCH", parts, { ...options, body }),
  delete: <T = void>(parts: readonly (string | number)[], options?: RequestOptions) => request<T>("DELETE", parts, options),
};
