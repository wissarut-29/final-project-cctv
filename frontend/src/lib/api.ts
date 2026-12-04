/* เรียก Backend FastAPI (/api/v1) จาก origin เดียวกัน · cookie session ทึบ ไม่เก็บ token ในเบราว์เซอร์ */
export const API = "/api/v1";

export class ApiError extends Error {
  constructor(message: string, public status: number, public code?: string) { super(message); }
}

type Opts = { method?: string; body?: unknown };
let onUnauthorized: (() => void) | null = null;
export const setUnauthorizedHandler = (fn: () => void) => { onUnauthorized = fn; };

export async function api<T = any>(path: string, { method = "GET", body }: Opts = {}): Promise<T> {
  const r = await fetch(API + path, {
    method, credentials: "same-origin",
    headers: body !== undefined ? { "Content-Type": "application/json" } : {},
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const j = await r.json().catch(() => ({}));
  if (r.status === 401 && path !== "/auth/login") onUnauthorized?.();
  if (!r.ok) throw new ApiError(j?.error?.message || `เกิดข้อผิดพลาด (${r.status})`, r.status, j?.error?.code);
  return j as T;
}
