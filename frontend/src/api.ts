type FieldError = { field?: string; location?: Array<string | number>; message?: string; code?: string };
type ErrorPayload = { code?: string; detail?: string; fieldErrors?: FieldError[] };

export class ApiError extends Error {
  code: string;
  fieldErrors: FieldError[];

  constructor(public status: number, payload: ErrorPayload = {}) {
    super(payload.detail || "Ошибка сервера");
    this.name = "ApiError";
    this.code = payload.code || "HTTP_ERROR";
    this.fieldErrors = payload.fieldErrors || [];
  }
}

export type User = { id: string; email: string; roles: string[]; version: number };
type Options = { method?: string; body?: unknown; headers?: HeadersInit; signal?: AbortSignal };
const GUEST_HEADER = "X-Recommendation-Token";
const guestTokens = new Map<string, string>();
let csrfToken: string | null = null;

function guestToken(id: string) {
  try {
    return guestTokens.get(id) ?? sessionStorage.getItem("plantselect:run:" + id);
  } catch {
    return guestTokens.get(id);
  }
}

function rememberGuestToken(id: string, token: string, expiresAt?: string) {
  guestTokens.set(id, token);
  try {
    // Limit old entries in long-running tabs and keep the latest successful run.
    const expiry = expiresAt ? Date.parse(expiresAt) : NaN;
    for (const key of Object.keys(sessionStorage)) {
      if (!key.startsWith("plantselect:expiry:")) continue;
      if (Number(sessionStorage.getItem(key)) <= Date.now()) {
        const runId = key.slice("plantselect:expiry:".length);
        sessionStorage.removeItem("plantselect:run:" + runId);
        sessionStorage.removeItem(key);
        guestTokens.delete(runId);
      }
    }
    sessionStorage.setItem("plantselect:run:" + id, token);
    if (Number.isFinite(expiry)) sessionStorage.setItem("plantselect:expiry:" + id, String(expiry));
  } catch {
    // The current page can still open the result if storage is unavailable.
  }
}

export async function api<T>(path: string, options: Options = {}): Promise<T> {
  const method = options.method ?? "GET";
  const headers = new Headers(options.headers);
  headers.set("Accept", "application/json");
  if (options.body !== undefined) headers.set("Content-Type", "application/json");
  if (!["GET", "HEAD"].includes(method.toUpperCase()) && csrfToken) headers.set("X-CSRF-Token", csrfToken);
  const recommendationId = method === "GET"
    ? /^\/recommendations\/([0-9a-f-]{36})(?:\/trace)?(?:\?|$)/i.exec(path)?.[1]
    : method === "POST" ? /^\/recommendations\/([0-9a-f-]{36})\/sensitivity$/i.exec(path)?.[1] : undefined;
  const token = recommendationId ? guestToken(recommendationId) : null;
  if (token) headers.set(GUEST_HEADER, token);
  let response: Response;
  try {
    response = await fetch("/api/v1" + path, {
      method, headers, signal: options.signal, credentials: "same-origin",
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });
  } catch (error) {
    if (options.signal?.aborted) throw error;
    throw new ApiError(0, { code: "NETWORK", detail: "Связь с сервером недоступна" });
  }
  const contentType = response.headers.get("Content-Type") ?? "";
  const payload = contentType.includes("json") ? await response.json() : undefined;
  if (!response.ok) throw new ApiError(response.status, payload);
  const newCsrf = response.headers.get("X-CSRF-Token");
  if (newCsrf) csrfToken = newCsrf;
  if (path === "/auth/logout") csrfToken = null;
  const newGuestToken = response.headers.get(GUEST_HEADER);
  if (newGuestToken && typeof payload?.id === "string") {
    rememberGuestToken(payload.id, newGuestToken, payload.expiresAt);
  }
  return payload as T;
}

export function displaySource(value?: string | null) {
  if (!value) return "";
  return /\bdemo\b/i.test(value) ? "Учебный набор PlantSelect" : value;
}

export function errorText(error: unknown) {
  if (!(error instanceof ApiError)) return "Не удалось выполнить запрос.";
  if (error.status === 401) return "Войдите в аккаунт или проверьте электронную почту и пароль.";
  if (error.status === 403) return "Недостаточно прав для этого действия.";
  if (error.status === 404) return "Запись недоступна.";
  if (error.status === 409) return "Данные изменились. Обновите страницу или скорректируйте поля.";
  if (error.status === 422) return "Проверьте заполненные поля.";
  if (error.status === 429) return "Слишком много попыток. Повторите через минуту.";
  if (error.status >= 500) return "Сервис временно недоступен. Повторите попытку.";
  return displaySource(error.message);
}
