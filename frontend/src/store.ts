import { useEffect, useState, useSyncExternalStore } from "react";

/* Loose typing on purpose: the snapshot mirrors the Python runtime and evolves with it. */
export type Any = any; // eslint-disable-line @typescript-eslint/no-explicit-any

export interface Evt {
  id: number;
  ts: number;
  topic: string;
  level: "info" | "warn" | "error";
  source: string;
  message: string;
  data: Any;
}

interface StoreShape {
  state: Any | null;
  events: Evt[];
  connected: boolean;
  version: number;
}

let store: StoreShape = { state: null, events: [], connected: false, version: 0 };
const listeners = new Set<() => void>();
const emit = () => {
  store = { ...store, version: store.version + 1 };
  listeners.forEach((l) => l());
};

let ws: WebSocket | null = null;
let ping: number | undefined;

export function connect() {
  const url = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`;
  ws = new WebSocket(url);
  ws.onopen = () => {
    store.connected = true;
    emit();
    ping = window.setInterval(() => ws?.readyState === 1 && ws.send("ping"), 15000);
  };
  ws.onmessage = (m) => {
    const msg = JSON.parse(m.data);
    if (msg.type === "hello") {
      store.state = msg.state;
      store.events = msg.events ?? [];
    } else if (msg.type === "state") {
      store.state = msg.state;
    } else if (msg.type === "event") {
      store.events = [...store.events.slice(-499), msg.event];
    }
    emit();
  };
  ws.onclose = () => {
    store.connected = false;
    window.clearInterval(ping);
    emit();
    setTimeout(connect, 1500);
  };
}

export function useStore(): StoreShape {
  return useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    () => store,
  );
}

export async function post(path: string): Promise<Any> {
  const r = await fetch(path, { method: "POST" });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? r.statusText);
  return r.json();
}

export async function del(path: string): Promise<Any> {
  const r = await fetch(path, { method: "DELETE" });
  return r.json();
}

export async function get<T = Any>(path: string): Promise<T> {
  const r = await fetch(path);
  if (!r.ok) throw new Error(r.statusText);
  const ct = r.headers.get("content-type") ?? "";
  return (ct.includes("json") ? r.json() : r.text()) as Promise<T>;
}

/** Fetch `path`, refetching whenever `dep` changes (and optionally on an interval). */
export function useFetch<T = Any>(path: string | null, dep: unknown = null, everyMs = 0): T | null {
  const [data, setData] = useState<T | null>(null);
  useEffect(() => {
    if (!path) return;
    let live = true;
    const load = () => get<T>(path).then((d) => live && setData(d)).catch(() => {});
    load();
    const t = everyMs ? window.setInterval(load, everyMs) : undefined;
    return () => {
      live = false;
      if (t) window.clearInterval(t);
    };
  }, [path, dep, everyMs]);
  return data;
}

export function useHash(): string[] {
  const read = () => (location.hash.replace(/^#\/?/, "") || "ops").split("/");
  const [h, setH] = useState(read);
  useEffect(() => {
    const on = () => setH(read());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return h;
}

/* ------------------------------------------------------------------ view mode (simple | expert) */
export type Mode = "simple" | "expert";
let mode: Mode = (() => {
  const q = new URLSearchParams(location.search).get("mode");
  if (q === "simple" || q === "expert") return q;
  try { return (localStorage.getItem("shpa-mode") as Mode) || "simple"; } catch { return "simple"; }
})();
const modeListeners = new Set<() => void>();

export function setMode(m: Mode) {
  mode = m;
  try { localStorage.setItem("shpa-mode", m); } catch { /* ignore */ }
  modeListeners.forEach((l) => l());
}

export function useMode(): Mode {
  return useSyncExternalStore(
    (cb) => {
      modeListeners.add(cb);
      return () => modeListeners.delete(cb);
    },
    () => mode,
  );
}

/* ------------------------------------------------------------------ formatting */
export const fmtInt = (n: number | null | undefined) => (n == null ? "–" : Math.round(n).toLocaleString("en-US"));
export const fmtPct = (n: number | null | undefined, d = 1) => (n == null ? "–" : `${(n * 100).toFixed(d)}%`);
export const fmtNum = (n: number | null | undefined, d = 2) => (n == null ? "–" : n.toFixed(d));
export const fmtTime = (ts: number) =>
  new Date(ts * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
export const fmtDur = (s: number | null | undefined) => {
  if (s == null) return "–";
  if (s < 1) return `${Math.round(s * 1000)} ms`;
  if (s < 90) return `${s.toFixed(1)} s`;
  return `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`;
};
export const ago = (ts: number, now: number) => fmtDur(Math.max(0, now - ts)) + " ago";

export const STATUS_TONE: Record<string, string> = {
  healthy: "ok", ok: "ok", resolved: "ok", promoted: "ok", stable: "ok", done: "ok", pass: "ok",
  degraded: "warn", warn: "warn", stale: "warn", awaiting_approval: "warn", escalated: "warn", blocked: "warn",
  canary: "accent", running: "accent", deploying: "accent", diagnosed: "accent", open: "bad", approved: "accent",
  failed: "bad", rolled_back: "bad", rejected: "bad", fail: "bad", error: "bad", abandoned: "neutral",
  retired: "neutral", candidate: "info", skipped: "neutral", pending: "neutral", idle: "neutral", aborted: "neutral",
};
export const tone = (s: string | undefined | null) => STATUS_TONE[s ?? ""] ?? "neutral";
export const human = (s: string | undefined | null) => (s ?? "").replace(/_/g, " ");


