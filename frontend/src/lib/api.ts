export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

const KEY = "baav_token";

export function getToken(): string | null {
  return localStorage.getItem(KEY);
}

export function saveToken(token: string) {
  localStorage.setItem(KEY, token);
  document.cookie = `baav_session=${encodeURIComponent(token)}; Path=/; SameSite=Lax`;
}

export function clearToken() {
  localStorage.removeItem(KEY);
  document.cookie = "baav_session=; Path=/; Max-Age=0; SameSite=Lax";
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (!(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(path, { ...options, headers });
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) {
    clearToken();
  }
  if (!response.ok) {
    const error = data.error || {};
    throw new ApiError(response.status, error.code || "error", error.message || "Не удалось выполнить запрос", error.details || {});
  }
  return data as T;
}
