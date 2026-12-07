const KEY = "baav_admin_token";

export function getToken() {
  return localStorage.getItem(KEY);
}

export function saveToken(token: string) {
  localStorage.setItem(KEY, token);
  document.cookie = `baav_admin_session=${encodeURIComponent(token)}; Path=/; SameSite=Lax`;
}

export function clearToken() {
  localStorage.removeItem(KEY);
  document.cookie = "baav_admin_session=; Path=/; Max-Age=0; SameSite=Lax";
}

export class ApiError extends Error {
  code: string;
  details: Record<string, unknown>;
  constructor(code: string, message: string, details: Record<string, unknown> = {}) {
    super(message);
    this.code = code;
    this.details = details;
  }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (!(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(path, { ...options, headers });
  if (response.status === 401) clearToken();
  const data = response.status === 204 ? {} : await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = data.error || {};
    throw new ApiError(error.code || "error", error.message || "Ошибка запроса", error.details || {});
  }
  return data as T;
}
