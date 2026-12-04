import { useLayoutEffect, useRef, useState } from "react";

export function useWidth<T extends HTMLElement>(): [React.RefObject<T>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(600);
  useLayoutEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver((e) => setW(Math.max(120, Math.floor(e[0].contentRect.width))));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

export interface Series {
  values: (number | null | undefined)[];
  color: string;
  area?: boolean;
  dash?: string;
}

interface LineProps {
  series: Series[];
  height?: number;
  min?: number;
  max?: number;
  threshold?: { value: number; label?: string };
  bad?: boolean[];        // per-index incident markers
  canary?: number[];      // per-index canary pct
  format?: (v: number) => string;
}

export function LineChart({ series, height = 96, min, max, threshold, bad, canary, format }: LineProps) {
  const [ref, W] = useWidth<HTMLDivElement>();
  const n = Math.max(...series.map((s) => s.values.length), 2);
  const all = series.flatMap((s) => s.values.filter((v): v is number => v != null && Number.isFinite(v)));
  if (threshold) all.push(threshold.value);
  let lo = min ?? Math.min(...all, 0);
  let hi = max ?? Math.max(...all, 1e-9);
  if (hi - lo < 1e-9) hi = lo + 1;
  const pad = { l: 34, r: 6, t: 6, b: 14 };
  const iw = W - pad.l - pad.r;
  const ih = height - pad.t - pad.b;
  const x = (i: number) => pad.l + (i / (n - 1)) * iw;
  const y = (v: number) => pad.t + ih - ((Math.min(Math.max(v, lo), hi) - lo) / (hi - lo)) * ih;
  const fmt = format ?? ((v: number) => (Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(2)));
  const path = (vals: Series["values"]) => {
    let d = "";
    let pen = false;
    vals.forEach((v, i) => {
      if (v == null || !Number.isFinite(v)) { pen = false; return; }
      d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      pen = true;
    });
    return d;
  };
  return (
    <div ref={ref}>
      <svg className="chart" width={W} height={height}>
        {[lo, (lo + hi) / 2, hi].map((t, i) => (
          <g key={i}>
            <line className="grid-l" x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} />
            <text x={pad.l - 6} y={y(t) + 3} textAnchor="end">{fmt(t)}</text>
          </g>
        ))}
        {bad?.map((b, i) => b && (
          <rect key={`b${i}`} x={x(i) - iw / (n - 1) / 2} width={Math.max(1, iw / (n - 1))} y={pad.t} height={ih}
            fill="var(--bad)" opacity={0.09} />
        ))}
        {canary?.map((c, i) => c > 0 && (
          <rect key={`c${i}`} x={x(i) - iw / (n - 1) / 2} width={Math.max(1, iw / (n - 1))} y={pad.t + ih - 3} height={3}
            fill="var(--accent)" opacity={0.25 + 0.75 * (c / 100)} />
        ))}
        {threshold && (
          <g>
            <line x1={pad.l} x2={W - pad.r} y1={y(threshold.value)} y2={y(threshold.value)} stroke="var(--warn)"
              strokeDasharray="4 3" strokeWidth={1} />
            {threshold.label && <text x={W - pad.r - 2} y={y(threshold.value) - 3} textAnchor="end" style={{ fill: "var(--warn)" }}>{threshold.label}</text>}
          </g>
        )}
        {series.map((s, k) => (
          <g key={k}>
            {s.area && (
              <path d={`${path(s.values)}L${x(s.values.length - 1)},${y(lo)}L${x(0)},${y(lo)}Z`} fill={s.color} opacity={0.08} />
            )}
            <path d={path(s.values)} fill="none" stroke={s.color} strokeWidth={1.5} strokeDasharray={s.dash} />
          </g>
        ))}
      </svg>
    </div>
  );
}

interface StackProps {
  rows: { a: number; b: number; c?: number }[];
  colors: [string, string, string?];
  height?: number;
}

/** Stacked columns: a (bottom), b (middle), c (top). */
export function StackBars({ rows, colors, height = 96 }: StackProps) {
  const [ref, W] = useWidth<HTMLDivElement>();
  const pad = { l: 34, r: 6, t: 6, b: 14 };
  const iw = W - pad.l - pad.r;
  const ih = height - pad.t - pad.b;
  const hi = Math.max(1, ...rows.map((r) => r.a + r.b + (r.c ?? 0)));
  const n = Math.max(rows.length, 1);
  const bw = iw / n;
  const y = (v: number) => (v / hi) * ih;
  return (
    <div ref={ref}>
      <svg className="chart" width={W} height={height}>
        {[0, hi / 2, hi].map((t, i) => (
          <g key={i}>
            <line className="grid-l" x1={pad.l} x2={W - pad.r} y1={pad.t + ih - y(t)} y2={pad.t + ih - y(t)} />
            <text x={pad.l - 6} y={pad.t + ih - y(t) + 3} textAnchor="end">{Math.round(t)}</text>
          </g>
        ))}
        {rows.map((r, i) => {
          const x0 = pad.l + i * bw + bw * 0.15;
          const w = Math.max(1, bw * 0.7);
          let base = pad.t + ih;
          return (
            <g key={i}>
              {[r.a, r.b, r.c ?? 0].map((v, k) => {
                if (!v) return null;
                const h = y(v);
                base -= h;
                return <rect key={k} x={x0} y={base} width={w} height={h} fill={colors[k] ?? "var(--fg-3)"} />;
              })}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

/** One square per batch: the pipeline's heartbeat. */
export function Heartbeat({ rows }: { rows: { status: string; canary_pct?: number; batch_id: number }[] }) {
  const color: Record<string, string> = { healthy: "var(--ok)", degraded: "var(--warn)", failed: "var(--bad)" };
  return (
    <div style={{ display: "flex", gap: 2, alignItems: "flex-end", height: 18 }}>
      {rows.map((r) => (
        <div key={r.batch_id} title={`batch ${r.batch_id}: ${r.status}${r.canary_pct ? ` (canary ${r.canary_pct}%)` : ""}`}
          style={{ flex: 1, minWidth: 2, height: r.canary_pct ? 18 : 12, background: color[r.status] ?? "var(--fg-3)",
                   opacity: r.status === "healthy" ? 0.55 : 1, outline: r.canary_pct ? "1px solid var(--accent)" : undefined }} />
      ))}
    </div>
  );
}

export function Meter({ value, threshold, tone = "var(--ok)" }: { value: number; threshold?: number; tone?: string }) {
  return (
    <div className="meter">
      <i style={{ width: `${Math.max(0, Math.min(1, value)) * 100}%`, background: tone }} />
      {threshold != null && <b style={{ left: `calc(${threshold * 100}% - 1px)` }} />}
    </div>
  );
}


