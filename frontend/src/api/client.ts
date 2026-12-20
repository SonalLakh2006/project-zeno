const API_BASE = "/api/v1";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export function getAccessToken(): string | null {
  return localStorage.getItem("zeno_access_token");
}

export function getRefreshToken(): string | null {
  return localStorage.getItem("zeno_refresh_token");
}

export function setTokens(access: string, refresh: string) {
  localStorage.setItem("zeno_access_token", access);
  localStorage.setItem("zeno_refresh_token", refresh);
}

export function clearTokens() {
  localStorage.removeItem("zeno_access_token");
  localStorage.removeItem("zeno_refresh_token");
}

async function tryRefresh(): Promise<boolean> {
  const rt = getRefreshToken();
  if (!rt) return false;
  try {
    const res = await fetch(`${API_BASE}/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: rt }),
    });
    if (!res.ok) return false;
    const data = await res.json();
    setTokens(data.access_token, data.refresh_token);
    return true;
  } catch {
    return false;
  }
}

export async function apiRequest<T = any>(
  path: string,
  options: RequestInit = {},
  retry = true
): Promise<T> {
  const headers = new Headers(options.headers || {});
  const token = getAccessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (res.status === 401 && retry && getRefreshToken()) {
    const ok = await tryRefresh();
    if (ok) return apiRequest<T>(path, options, false);
    clearTokens();
  }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      msg = err.detail || msg;
    } catch {
      /* ignore parse error */
    }
    throw new ApiError(res.status, msg);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

export async function downloadWithAuth(path: string, filename: string): Promise<void> {
  const headers = new Headers();
  const token = getAccessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const res = await fetch(`${API_BASE}${path}`, { headers });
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
  onEvent: (event: { type: string; text?: string; detail?: string; message_id?: string; provider?: string; model?: string; sources?: string[] }) => void
): Promise<void> {
  const token = getAccessToken();
  const res = await fetch(`${API_BASE}/mentor/conversations/${conversationId}/messages`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ content }),
  });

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
