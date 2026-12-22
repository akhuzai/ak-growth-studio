// Thin API client. The session lives in an HttpOnly cookie; state-changing calls send the CSRF token.
import { useCallback, useEffect, useRef, useState } from "react";

let csrf: string | null = null;
export const setCsrf = (t: string | null) => { csrf = t; };
export const getCsrf = () => csrf;

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

// FastAPI returns `detail` as a string, an object, or (validation errors) a list of {loc, msg}. Never show "[object Object]".
export function errorText(data: any, status: number): string {
  const d = data && typeof data === "object" ? (data.detail ?? data.message) : data;
  if (typeof d === "string" && d) return d.slice(0, 500);
  if (Array.isArray(d)) {
    return d.map((x: any) => {
      const field = Array.isArray(x?.loc) ? x.loc.filter((p: any) => p !== "body" && typeof p === "string").join(".") : "";
      const msg = typeof x?.msg === "string" ? x.msg : typeof x === "string" ? x : JSON.stringify(x);
      return field ? `${field}: ${msg}` : msg;
    }).join(" · ");
  }
  if (d && typeof d === "object") return d.message || d.msg || JSON.stringify(d).slice(0, 300);
  return `HTTP ${status}`;
}

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown } = {}): Promise<T> {
  const method = opts.method || (opts.body !== undefined ? "POST" : "GET");
  const headers: Record<string, string> = {};
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET" && csrf) headers["X-CSRF-Token"] = csrf;
  const r = await fetch(path, { method, headers, credentials: "same-origin", body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined });
  if (r.status === 401 && !path.startsWith("/api/auth")) {
    window.dispatchEvent(new Event("akgs-unauthorized"));
  }
  const text = await r.text();
  let data: any = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!r.ok) throw new ApiError(r.status, errorText(data, r.status));
  return data as T;
}

export const post = <T = any>(path: string, body: unknown = {}) => api<T>(path, { method: "POST", body });
export const patch = <T = any>(path: string, body: unknown) => api<T>(path, { method: "PATCH", body });
export const put = <T = any>(path: string, body: unknown) => api<T>(path, { method: "PUT", body });
export const del = <T = any>(path: string) => api<T>(path, { method: "DELETE" });

export function useApi<T = any>(path: string | null, deps: unknown[] = [], pollMs = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(!!path);
  const alive = useRef(true);
  const load = useCallback(async () => {
    if (!path) return;
    try {
      const d = await api<T>(path);
      if (alive.current) { setData(d); setError(null); }
    } catch (e: any) {
      if (alive.current) setError(e.message || String(e));
    } finally {
      if (alive.current) setLoading(false);
    }
  }, [path]);
  useEffect(() => {
    alive.current = true;
    setLoading(!!path);
    load();
    let t: any;
    if (pollMs) t = setInterval(load, pollMs);
    // the top-bar Refresh button fires this when Instagram data has been fetched: every open page reloads
    const onRefresh = () => { load(); };
    window.addEventListener("akgs:refresh", onRefresh);
    return () => { alive.current = false; if (t) clearInterval(t); window.removeEventListener("akgs:refresh", onRefresh); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, pollMs, ...deps]);
  return { data, error, loading, reload: load, setData };
}

export const fmt = (v: number | null | undefined, digits = 0): string => {
  if (v === null || v === undefined || Number.isNaN(v)) return "N/A";
  if (Math.abs(v) >= 1_000_000) return (v / 1_000_000).toFixed(1) + "M";
  if (Math.abs(v) >= 10_000) return (v / 1000).toFixed(1) + "K";
  return v.toLocaleString(undefined, { maximumFractionDigits: digits });
};

// All timestamps from the API are UTC; display in Bahrain time (UTC+3).
export const bh = (iso?: string | null, withDate = true): string => {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString("en-GB", { timeZone: "Asia/Bahrain", hour: "2-digit", minute: "2-digit", ...(withDate ? { day: "2-digit", month: "short" } : {}) });
};
export const ago = (iso?: string | null): string => {
  if (!iso) return "—";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  const ar = document.documentElement.lang === "ar";
  if (s < 60) return ar ? "الحين" : "just now";
  if (s < 3600) return ar ? `قبل ${Math.floor(s / 60)} د` : `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return ar ? `قبل ${Math.floor(s / 3600)} س` : `${Math.floor(s / 3600)}h ago`;
  return ar ? `قبل ${Math.floor(s / 86400)} يوم` : `${Math.floor(s / 86400)}d ago`;
};
