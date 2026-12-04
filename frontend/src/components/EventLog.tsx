import { useMemo, useState } from "react";
import type { Evt } from "../store";

const FILTERS: [string, (e: Evt) => boolean][] = [
  ["all", () => true],
  ["agent", (e) => e.source === "agent" || e.source === "detector" || e.topic.startsWith("incident")],
  ["deploy", (e) => e.topic.startsWith("deploy")],
  ["pipeline", (e) => e.source === "pipeline"],
  ["chaos", (e) => e.source === "chaos" || e.source === "operator"],
];

/** Events a day-to-day operator cares about: everything except routine healthy batch runs. */
export const important = (e: Evt) => !(e.topic === "pipeline.run" && e.level === "info") && e.topic !== "runtime";

export function EventLog({ events, height = 360, compact = false }: { events: Evt[]; height?: number; compact?: boolean }) {
  const [f, setF] = useState("all");
  const rows = useMemo(() => {
    const fn = compact ? important : FILTERS.find((x) => x[0] === f)![1];
    return events.filter(fn).slice(-220).reverse();
  }, [events, f, compact]);
  return (
    <div>
      {!compact && (
        <div className="row" style={{ padding: "8px 14px", borderBottom: "1px solid var(--line)" }}>
          <div className="seg">
            {FILTERS.map(([k]) => (
              <button key={k} className={f === k ? "on" : ""} onClick={() => setF(k)}>{k}</button>
            ))}
          </div>
          <span className="spacer" />
          <span className="faint mono" style={{ fontSize: 11 }}>{events.length} events</span>
        </div>
      )}
      <div className="log" style={{ height, paddingTop: 6 }}>
        {rows.map((e) => (
          <div key={e.id} className={`e ${e.level} ${e.source === "agent" || e.source === "deployer" ? "agent" : ""}`}>
            <span className="t">{new Date(e.ts * 1000).toLocaleTimeString("en-GB")}</span>
            <span className="s">{e.source}</span>
            <span className="m">{e.message}</span>
          </div>
        ))}
        {!rows.length && <div className="empty">{compact ? "Nothing to report. Routine batches are running normally." : "No events yet"}</div>}
      </div>
    </div>
  );
}


