import { StepIcon } from "./Icons";
import { fmtDur, type Any } from "../store";

export const STEPS: [string, string][] = [
  ["detect", "Detect"], ["diagnose", "Diagnose"], ["retrieve", "Retrieve"], ["generate", "Generate"],
  ["validate", "Validate"], ["deploy", "Deploy"], ["learn", "Learn"],
];

export function StageRail({ inc, now, compact = false }: { inc: Any; now: number; compact?: boolean }) {
  if (compact) {
    return (
      <div className="rail" style={{ gridTemplateColumns: "repeat(7, minmax(0,1fr))" }}>
        {STEPS.map(([k, label]) => {
          const s = inc.steps?.[k] ?? { status: "pending" };
          return (
            <div key={k} className={`st ${s.status}`} title={`${label}: ${s.summary ?? s.status}`}
              style={{ padding: "7px 0 8px", display: "flex", flexDirection: "column", alignItems: "center", gap: 3 }}>
              <StepIcon status={s.status} />
              <span style={{ fontSize: 10, color: "var(--fg-2)", letterSpacing: "0.04em" }}>{label.slice(0, 4).toUpperCase()}</span>
            </div>
          );
        })}
      </div>
    );
  }
  return (
    <div className="rail">
      {STEPS.map(([k, label], i) => {
        const s = inc.steps?.[k] ?? { status: "pending" };
        const dur = s.started_at ? (s.ended_at ?? now) - s.started_at : null;
        return (
          <div key={k} className={`st ${s.status}`}>
            <div className="n">
              <StepIcon status={s.status} />
              <span className="ix">{String(i + 1).padStart(2, "0")}</span>
              <span>{label}</span>
            </div>
            <div className="d">{s.summary ?? (s.status === "pending" ? "waiting" : "")}</div>
            <div className="tm">{dur != null ? fmtDur(dur) : " "}</div>
          </div>
        );
      })}
    </div>
  );
}


