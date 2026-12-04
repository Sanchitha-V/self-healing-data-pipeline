import { useWidth } from "./Charts";
import type { Any } from "../store";

const KIND: Record<string, string> = {
  source: "source", task: "task", check: "check", model: "model", table: "table", consumer: "consumer",
};

/** Live DAG of the monitored pipeline; edge style reflects data flow / breakage. */
export function Lineage({ state }: { state: Any }) {
  const [ref, W] = useWidth<HTMLDivElement>();
  const lineage: Any[] = state.pipeline.lineage;
  const nodes: Record<string, Any> = state.pipeline.nodes;
  const inc = state.incident;
  const agentOn = inc && !inc.closed_at;
  const canary = state.canary?.status === "running" ? state.canary : null;
  const q = state.quarantine;

  const n = lineage.length;
  const gap = 22;
  const nw = Math.max(92, (W - gap * (n - 1)) / n);
  const nh = 62;
  const top = 34;
  const H = top + nh + 34;
  const xOf = (i: number) => i * (nw + gap);

  const stgIdx = lineage.findIndex((l) => l.id === "stg");
  const qIdx = lineage.findIndex((l) => l.id === "quality");

  return (
    <div className="lineage" ref={ref}>
      <svg width={W} height={H}>
        {lineage.slice(0, -1).map((l, i) => {
          const a = nodes[l.id]?.status;
          const b = nodes[lineage[i + 1].id]?.status;
          const cls = a === "failed" || b === "failed" ? "bad" : b === "stale" || b === "skipped" ? "stale" : "flow";
          const y = top + nh / 2;
          return <path key={l.id} className={`lin-edge ${cls}`} d={`M${xOf(i) + nw},${y} L${xOf(i + 1)},${y}`} />;
        })}
        {lineage.map((l, i) => {
          const st = nodes[l.id] ?? {};
          const focus = agentOn && l.id === "stg";
          return (
            <g key={l.id} className={`lin-node ${st.status} ${focus ? "focus" : ""}`} transform={`translate(${xOf(i)},${top})`}>
              <title>{`${l.label}: ${st.detail ?? ""}`}</title>
              <rect className="box" width={nw} height={nh} rx={3} />
              <text className="kind" x={10} y={16}>{KIND[l.kind]}</text>
              <circle cx={nw - 12} cy={13} r={3.5}
                fill={st.status === "ok" ? "var(--ok)" : st.status === "failed" ? "var(--bad)" :
                  st.status === "idle" ? "var(--fg-3)" : "var(--warn)"} />
              <text x={10} y={34}>{l.label.length * 7.3 > nw - 16 ? l.label.slice(0, Math.floor((nw - 16) / 7.3) - 1) + "…" : l.label}</text>
              <text className="meta" x={10} y={51}>
                {st.ms != null ? `${st.ms < 10 ? st.ms.toFixed(1) : Math.round(st.ms)} ms` : ""}
                {st.status && st.status !== "ok" && st.status !== "idle" ? `  ${st.status}` : ""}
              </text>
            </g>
          );
        })}
        {/* version badge above the patchable model */}
        {stgIdx >= 0 && (
          <g transform={`translate(${xOf(stgIdx)},6)`}>
            <text x={0} y={14} style={{ fill: "var(--fg-2)", font: "500 11px var(--mono)" }}>
              v{state.pipeline.stable_version} stable
              {canary ? `  ·  v${canary.version} canary ${canary.pct}%` : ""}
            </text>
          </g>
        )}
        {agentOn && stgIdx >= 0 && (
          <g transform={`translate(${xOf(stgIdx)},${top + nh + 8})`}>
            <rect width={nw * 2 + gap} height={20} rx={2} fill="var(--accent-dim)" />
            <text x={8} y={14} style={{ fill: "var(--accent)", font: "500 11px var(--mono)" }}>
              agent ▸ {inc.id} · {currentStep(inc)}
            </text>
          </g>
        )}
        {!agentOn && q?.partitions > 0 && qIdx >= 0 && (
          <text x={xOf(qIdx) + 2} y={top + nh + 22} style={{ fill: "var(--warn)", font: "11px var(--mono)" }}>
            {q.rows} rows quarantined ({q.partitions} partitions)
          </text>
        )}
        {agentOn && q?.partitions > 0 && qIdx >= 0 && (
          <text x={xOf(qIdx + 1) + gap} y={top + nh + 22} style={{ fill: "var(--warn)", font: "11px var(--mono)" }}>
            {q.rows} rows held in quarantine
          </text>
        )}
      </svg>
    </div>
  );
}

export function currentStep(inc: Any): string {
  const order = ["detect", "diagnose", "retrieve", "generate", "validate", "deploy", "learn"];
  if (inc.status === "awaiting_approval") return "awaiting human approval";
  const running = order.find((s) => inc.steps?.[s]?.status === "running");
  if (running) return running;
  const last = [...order].reverse().find((s) => inc.steps?.[s]?.status && inc.steps[s].status !== "pending");
  return last ?? "detect";
}


