import { useState } from "react";
import { IChaos, IX } from "../components/Icons";
import { del, post, useFetch, useMode, type Any } from "../store";

const CAT_TONE: Record<string, string> = {
  schema: "bad", quality: "warn", contract: "info", freshness: "info", semantic: "accent", drill: "neutral",
};

export function Chaos({ state }: { state: Any }) {
  const faults: Any[] = state.faults;
  const [busy, setBusy] = useState<string | null>(null);
  const raw = useFetch<Any>("/api/raw", state.pipeline.last_run?.batch_id);
  const contract = useFetch<Any>("/api/contract");
  const diff = state.pipeline.last_run?.schema_diff;
  const exps: Any[] = state.pipeline.last_run?.expectations ?? [];
  const anyActive = faults.some((f) => f.active);
  const mode = useMode();

  const toggle = async (f: Any) => {
    setBusy(f.key);
    try {
      if (f.active) await del(`/api/faults/${f.key}`);
      else await post(`/api/faults/${f.key}`);
    } finally {
      setBusy(null);
    }
  };

  const drifted = new Set<string>([...(diff?.added ?? []).map((a: Any) => a.column), ...(diff?.type_changed ?? []).map((t: Any) => t.column)]);

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Test faults</h1>
          <p>Simulate a real-world data problem and watch the agent handle it. Pick a fault, press Inject, then open
            Incidents. Clear the fault when you are done.</p>
        </div>
        <span className="spacer" />
        <button className="btn" disabled={!anyActive} onClick={() => del("/api/faults/all")}><IX size={13} />Clear all faults</button>
      </div>

      <div className="panel">
        <header><h3>Fault catalogue</h3><span className="muted" style={{ fontSize: 12 }}>6 the agent fixes on its own · 1 that needs a person · 1 rollback drill</span></header>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(4, minmax(0, 1fr))" }}>
          {faults.map((f) => (
            <div key={f.key} className={`fault-card ${f.active ? "active" : ""}`}>
              <div className="row">
                <span className={`pill ${CAT_TONE[f.category]}`}>{f.category}</span>
                {!f.auto_healable && f.category !== "drill" && <span className="pill outline">needs human</span>}
                <span className="spacer" />
                {f.active && <span className="pill bad"><span className="dot live" />active</span>}
              </div>
              <h4>{f.title}</h4>
              <p>{f.description}</p>
              {mode === "expert" && <div className="sym">{f.symptom}</div>}
              {mode === "expert" && f.params && <div className="mono faint" style={{ fontSize: 11 }}>{JSON.stringify(f.params)}</div>}
              <span className="spacer" />
              <div>
                <button className={`btn sm ${f.active ? "" : "primary"}`} disabled={busy === f.key || !state.warmed} onClick={() => toggle(f)}>
                  {f.active ? <><IX size={12} />Clear</> : <><IChaos size={12} />Inject</>}
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>

      {mode === "expert" && <div className="grid" style={{ gridTemplateColumns: "minmax(0, 1.4fr) minmax(0, 1fr)", marginTop: 12, alignItems: "start" }}>
        <div className="panel">
          <header><h3>Upstream payload</h3><span className="muted" style={{ fontSize: 12 }}>batch #{raw?.batch_id} as received · highlighted = drifted vs contract</span></header>
          <div className="scroll-x">
            {raw && (
              <table className="t mono" style={{ fontSize: 11.5 }}>
                <thead><tr>{raw.columns.map((c: string) => (
                  <th key={c} style={{ textTransform: "none", letterSpacing: 0, color: drifted.has(c) ? "var(--bad)" : undefined }}>
                    {c}<div className="faint" style={{ fontWeight: 400 }}>{raw.dtypes[c]}</div>
                  </th>))}</tr></thead>
                <tbody>{raw.rows.map((r: string[], i: number) => (
                  <tr key={i}>{r.map((v, j) => <td key={j} className={drifted.has(raw.columns[j]) ? "hl-cell" : ""} style={{ whiteSpace: "nowrap" }}>{v}</td>)}</tr>
                ))}</tbody>
              </table>
            )}
          </div>
          {diff?.missing?.length > 0 && (
            <div className="body bad" style={{ borderTop: "1px solid var(--line)", fontSize: 12.5 }}>
              Contract columns missing from payload: <span className="mono">{diff.missing.join(", ")}</span>
            </div>
          )}
        </div>

        <div className="panel">
          <header><h3>Staging contract</h3><span className="muted" style={{ fontSize: 12 }}>last run, stable partition</span></header>
          <table className="t">
            <tbody>
              {(exps.length ? exps : (contract?.expectations ?? []).map((e: Any) => ({ name: e.name }))).map((e: Any) => (
                <tr key={e.name}>
                  <td style={{ width: 18 }}>{e.passed == null ? <span className="faint">–</span> : e.passed ? <span className="ok">●</span> : <span className="bad">●</span>}</td>
                  <td className="mono" style={{ fontSize: 11.5 }}>{e.name}</td>
                  <td className="faint" style={{ fontSize: 11.5 }}>{e.detail}</td>
                </tr>
              ))}
              {!exps.length && state.pipeline.last_run?.error && (
                <tr><td /><td colSpan={2} className="bad" style={{ fontSize: 12 }}>suite not run: transform raised {state.pipeline.last_run.error.type}</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>}
    </div>
  );
}


