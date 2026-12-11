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

type FastAPIErrorDetail = Array<{
  loc?: Array<string | number>;
  msg?: string;
  type?: string;
}>;

// Frequent backend details localized for the UI. Unknown details fall through
// so developers still see the raw message.
const DETAIL_MESSAGES: Record<string, string> = {
  "Invalid credentials": "Contraseña incorrecta.",
  "LLM not configured": "El proveedor LLM no está configurado.",
  "A cycle is already running": "Ya hay un ciclo en ejecución.",
  "Too many login attempts": "Demasiados intentos. Espera un minuto.",
  "Invalid base_url": "La URL base no es válida.",
  "Invalid provider": "Proveedor no válido.",
  "chat_id must be numeric": "El chat ID debe ser numérico.",
  "User already exists": "El acceso ya está configurado.",
  "Invalid or expired token": "Sesión no válida o expirada.",
};

export function localizeDetail(detail: string): string {
  return DETAIL_MESSAGES[detail] ?? detail;
}

function formatFastAPIErrors(detail: unknown): string {
  if (!Array.isArray(detail)) return "";
  const items = detail as FastAPIErrorDetail;
  const mensajes = items.map((item) => {
    const campo = Array.isArray(item.loc) && item.loc.length > 0
      ? String(item.loc[item.loc.length - 1])
      : "campo";
    return `${campo}: ${item.msg ?? "error de validación"}`;
  });
  return mensajes.join("; ");
}

async function readDetail(response: Response): Promise<string> {
  try {
    const body = await response.json();
    if (typeof body === "string") return localizeDetail(body);
    if (body !== null && typeof body === "object") {
      if (typeof body.detail === "string") return localizeDetail(body.detail);
      if (typeof body.message === "string") return localizeDetail(body.message);
      if (Array.isArray(body.detail)) {
        return formatFastAPIErrors(body.detail);
      }
    }
  } catch {
    // El cuerpo no es JSON; se usa el statusText por defecto.
  }
  return localizeDetail(response.statusText);
}

export interface ApiInit extends RequestInit {
  redirectOn401?: boolean;
}

export async function api<T>(
  path: string,
  init: ApiInit = {}
): Promise<T> {
  const { redirectOn401 = true, ...rest } = init;

  let token: string | null = null;
  if (typeof window !== "undefined") {
    token = localStorage.getItem(TOKEN_KEY);
  }

  const headersMap: Record<string, string> = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
  if (rest.headers) {
    for (const [key, value] of Object.entries(rest.headers as Record<string, string>)) {
      headersMap[key] = value;
    }
  }

  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, { ...rest, headers: headersMap });
  } catch {
    throw new ApiError(0, "No se pudo conectar con la API");
  }

  if (response.status === 401) {
    const detail = await readDetail(response);
    clearToken();
    const alreadyLogin =
      typeof window !== "undefined" && window.location.pathname === "/login";
    if (redirectOn401 && !alreadyLogin && typeof window !== "undefined") {
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.href = "/login";
    }
    throw new ApiError(401, detail || "No autorizado");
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
