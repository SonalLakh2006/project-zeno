const API_BASE = "/api/v1";
const CSRF_COOKIE_NAME = "zeno_csrf_token";
const CSRF_HEADER_NAME = "X-CSRF-Token";
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS", "TRACE"]);

export class ApiError extends Error {
  status: number;
  mfaRequired?: boolean;
  constructor(status: number, message: string, mfaRequired?: boolean) {
    super(message);
    this.status = status;
    this.mfaRequired = mfaRequired;
  }
}

export function clearLegacyTokens() {
  try {
    localStorage.removeItem("zeno_access_token");
    localStorage.removeItem("zeno_refresh_token");
  } catch {
    /* ignore storage errors */
  }
}

// Proactively remove any tokens left over in localStorage from earlier versions.
clearLegacyTokens();

export function getCsrfToken(): string {
  if (typeof document === "undefined") return "";
  const prefix = `${CSRF_COOKIE_NAME}=`;
  const parts = document.cookie.split(";");
  for (const part of parts) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length));
    }
  }
  return "";
}

async function ensureCsrfToken(): Promise<string> {
  const existing = getCsrfToken();
  if (existing) return existing;
  try {
    const res = await fetch(`${API_BASE}/auth/csrf`, { credentials: "include" });
    if (res.ok) {
      const data = await res.json();
      return data.csrf_token || getCsrfToken();
    }
  } catch {
    /* ignore */
  }
  return getCsrfToken();
}

export async function authFetch(path: string, options: RequestInit = {}): Promise<Response> {
  const method = (options.method || "GET").toUpperCase();
  const headers = new Headers(options.headers || {});
  headers.set("X-Zeno-Client", "web");
  if (!SAFE_METHODS.has(method)) {
    const csrf = getCsrfToken() || (await ensureCsrfToken());
    if (csrf) headers.set(CSRF_HEADER_NAME, csrf);
  }
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  return fetch(`${API_BASE}${path}`, {
    ...options,
    method,
    headers,
    credentials: "include",
  });
}

let inflightRefresh: Promise<boolean> | null = null;

async function tryRefresh(): Promise<boolean> {
  if (inflightRefresh) return inflightRefresh;
  inflightRefresh = (async () => {
    try {
      const csrf = getCsrfToken() || (await ensureCsrfToken());
      const headers: Record<string, string> = {
        "Content-Type": "application/json",
        "X-Zeno-Client": "web",
      };
      if (csrf) headers[CSRF_HEADER_NAME] = csrf;
      const res = await fetch(`${API_BASE}/auth/refresh`, {
        method: "POST",
        headers,
        credentials: "include",
        body: JSON.stringify({}),
      });
      return res.ok;
    } catch {
      return false;
    } finally {
      inflightRefresh = null;
    }
  })();
  return inflightRefresh;
}

export async function apiRequest<T = any>(
  path: string,
  options: RequestInit = {},
  retry = true
): Promise<T> {
  const res = await authFetch(path, options);
  const isAuthPreFlight =
    path === "/auth/login" ||
    path === "/auth/register" ||
    path === "/auth/refresh" ||
    path === "/auth/forgot-password" ||
    path === "/auth/reset-password";

  if (res.status === 401 && retry && !isAuthPreFlight) {
    const ok = await tryRefresh();
    if (ok) return apiRequest<T>(path, options, false);
  }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    let mfaRequired = false;
    try {
      const err = await res.json();
      msg = err.detail || msg;
      mfaRequired = Boolean(err.mfa_required);
    } catch {
      /* ignore parse error */
    }
    throw new ApiError(res.status, msg, mfaRequired);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

export async function downloadWithAuth(path: string, filename: string, retry = true): Promise<void> {
  const res = await authFetch(path, { method: "GET" });
  if (res.status === 401 && retry) {
    const ok = await tryRefresh();
    if (ok) return downloadWithAuth(path, filename, false);
  }
  if (!res.ok) throw new ApiError(res.status, `Download failed (${res.status})`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export async function streamMentorMessage(
  conversationId: string,
  content: string,
  onEvent: (event: { type: string; text?: string; detail?: string; message_id?: string; provider?: string; model?: string; sources?: string[] }) => void,
  retry = true
): Promise<void> {
  const res = await authFetch(`/mentor/conversations/${conversationId}/messages`, {
    method: "POST",
    body: JSON.stringify({ content }),
  });

  if (res.status === 401 && retry) {
    const ok = await tryRefresh();
    if (ok) return streamMentorMessage(conversationId, content, onEvent, false);
  }

  if (!res.ok) {
    let msg = `AI Mentor unavailable (${res.status})`;
    try {
      const err = await res.json();
      msg = err.detail || msg;
    } catch {
      /* ignore */
    }
    throw new ApiError(res.status, msg);
  }

  const reader = res.body?.getReader();
  if (!reader) throw new ApiError(500, "Streaming response body missing.");
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() || "";
    for (const part of parts) {
      const line = part.trim();
      if (line.startsWith("data:")) {
        try {
          onEvent(JSON.parse(line.slice(5).trim()));
        } catch {
          /* ignore partial */
        }
      }
    }
  }
}
