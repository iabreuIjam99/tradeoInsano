import { clearToken } from "./auth";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
const TOKEN_KEY = "tradeo_token";

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(status: number, detail: string) {
    super(detail || `Error ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function readDetail(response: Response): Promise<string> {
  try {
    const body = await response.json();
    if (typeof body === "string") return body;
    if (body !== null && typeof body === "object") {
      if (typeof body.detail === "string") return body.detail;
      if (typeof body.message === "string") return body.message;
    }
  } catch {
    // El cuerpo no es JSON; se usa el statusText por defecto.
  }
  return response.statusText;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  let token: string | null = null;
  if (typeof window !== "undefined") {
    token = localStorage.getItem(TOKEN_KEY);
  }

  const headersMap: Record<string, string> = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
  if (init.headers) {
    for (const [key, value] of Object.entries(init.headers as Record<string, string>)) {
      headersMap[key] = value;
    }
  }

  const response = await fetch(`${API_URL}${path}`, { ...init, headers: headersMap });

  if (response.status === 401) {
    clearToken();
    if (typeof window !== "undefined") {
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.href = "/login";
    }
    throw new ApiError(401, "No autorizado");
  }

  if (!response.ok) {
    const detail = await readDetail(response);
    throw new ApiError(response.status, detail);
  }

  if (response.status === 204) {
    return undefined as unknown as T;
  }

  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    return response.json();
  }
  return (await response.text()) as unknown as T;
}
