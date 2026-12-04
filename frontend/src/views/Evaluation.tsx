import { useState } from "react";
import { IPlay } from "../components/Icons";
import { fmtTime, post, useFetch, type Any } from "../store";

const SYS = ["B1", "B2", "B3", "OURS", "OURS-NM"];
const METRICS: { key: string; label: string; unit: string; better: "hi" | "lo"; fmt: (v: number) => string }[] = [
  { key: "detection_rate", label: "Detection rate", unit: "%", better: "hi", fmt: (v) => v.toFixed(1) },
  { key: "ttd_s", label: "Time to detect", unit: "s", better: "lo", fmt: (v) => v.toFixed(3) },
  { key: "rca_top1", label: "Root-cause top-1 accuracy", unit: "%", better: "hi", fmt: (v) => v.toFixed(1) },
  { key: "fix_success", label: "Fix success rate", unit: "%", better: "hi", fmt: (v) => v.toFixed(1) },
  { key: "false_deploy", label: "False-deployment rate", unit: "%", better: "lo", fmt: (v) => v.toFixed(1) },
  { key: "mttr_s", label: "Mean time to repair", unit: "s", better: "lo", fmt: (v) => v.toFixed(2) },
  { key: "unsafe_escalated", label: "Out-of-catalogue fault escalated", unit: "%", better: "hi", fmt: (v) => v.toFixed(0) },
];

export function Evaluation({ state }: { state: Any }) {
  const [tick, setTick] = useState(0);
  const st = useFetch<Any>("/api/bench", tick, 1500);
  const [trials, setTrials] = useState(3);
  const [gen, setGen] = useState("auto");
  const res = st?.results;
  const sum = res?.summary ?? {};

  const run = async () => {
    await post(`/api/bench/run?trials=${trials}&generator=${gen}`).catch(() => {});
    setTick((t) => t + 1);
  };

  const best = (key: string, better: "hi" | "lo") => {
    // time metrics are trade-offs (B3 is fast because it skips validation), so only rates are ranked
    if (key === "ttd_s" || key === "mttr_s") return null;
    const vals = SYS.map((s) => sum[s]?.[key]).filter((v) => v != null) as number[];
    if (!vals.length) return null;
    return better === "hi" ? Math.max(...vals) : Math.min(...vals);
  };

  const faults: string[] = res?.faults ?? [];
  const rows: Any[] = res?.rows ?? [];
  const cell = (sys: string, fault: string) => {
    const rs = rows.filter((r) => r.system === sys && r.fault === fault);
    if (!rs.length) return null;
    const fixed = rs.filter((r) => r.fixed).length;
    const esc = rs.filter((r) => r.escalated).length;
    const det = rs.filter((r) => r.detected).length;
    const bad = rs.filter((r) => r.false_deploy).length;
    return { n: rs.length, fixed, esc, det, bad };
  };

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Evaluation</h1>
          <p>Fault-injection benchmark: every system sees the same seeded feed and the same injected faults, and fixes are
            scored against ground truth (the clean batch the injector kept). B1 to B3 are baselines; OURS-NM is the agent
            without incident memory.</p>
        </div>
      </div>

      <div className="panel" style={{ marginBottom: 12 }}>
        <div className="body row" style={{ gap: 14, flexWrap: "wrap" }}>
          <span className="label">Trials per fault</span>
          <div className="seg">{[1, 3, 5].map((n) => <button key={n} className={trials === n ? "on" : ""} onClick={() => setTrials(n)}>{n}</button>)}</div>
          <span className="label">Repair engine</span>
          <div className="seg">
            {[["auto", state.llm.available ? "Gemini" : "auto"], ["playbook", "Playbook"]].map(([k, l]) => (
              <button key={k} className={gen === k ? "on" : ""} onClick={() => setGen(k)}>{l}</button>))}
          </div>
          <button className="btn primary" disabled={st?.running} onClick={run}><IPlay size={12} />{st?.running ? "Running…" : "Run benchmark"}</button>
          <span className="spacer" />
          {st?.running && (
            <div style={{ width: 360 }}>
              <div className="row" style={{ fontSize: 12 }}><span className="mono">{st.current}</span><span className="spacer" /><span className="mono">{st.progress}/{st.total}</span></div>
              <div className="meter" style={{ marginTop: 6 }}><i style={{ width: `${(st.progress / Math.max(1, st.total)) * 100}%`, background: "var(--accent)" }} /></div>
            </div>
          )}
          {!st?.running && res && (
            <span className="faint" style={{ fontSize: 12 }}>
              last run {fmtTime(res.finished_at)} · {res.trials} trial(s) × {res.faults.length} faults × 5 systems · {res.duration_s}s ·
              engine <b className="mono">{res.generator}{res.model ? ` (${res.model})` : ""}</b>
            </span>
          )}
        </div>
      </div>

      {res ? (
        <>
          <div className="panel">
            <header><h3>Results</h3><span className="muted" style={{ fontSize: 12 }}>measured, not targets · best rate per row highlighted</span></header>
            <table className="t">
              <thead>
                <tr><th>Metric</th>{SYS.map((s) => <th key={s} className="r">{s}<div style={{ textTransform: "none", letterSpacing: 0, fontWeight: 400, color: "var(--fg-3)", whiteSpace: "normal", maxWidth: 170, marginLeft: "auto" }}>{sum[s]?.label}</div></th>)}</tr>
              </thead>
              <tbody>
                {METRICS.map((m) => {
                  const b = best(m.key, m.better);
                  return (
                    <tr key={m.key}>
                      <td>{m.label} <span className="faint">({m.unit})</span></td>
                      {SYS.map((s) => {
                        const v = sum[s]?.[m.key];
                        return <td key={s} className={`r mono ${v != null && v === b ? "hl-cell" : ""}`}>{v == null ? <span className="faint">n/a</span> : m.fmt(v)}</td>;
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <div className="body faint" style={{ borderTop: "1px solid var(--line)", fontSize: 12, lineHeight: 1.6 }}>
              n/a: the system has no repair stage (B1, B2) or produced no value. MTTR is wall-clock from detection to 100% promotion,
              including sandbox validation and a 4-stage canary at the benchmark's 0.25 s batch cadence.
              {res.generator === "playbook" && <> <b className="warn">Playbook mode:</b> B3 uses the same deterministic templates, so its patches
                are correct by construction and it differs from OURS only by deploying the out-of-catalogue fault without review.
                Run with Gemini to measure how unvalidated LLM patches behave.</>}
            </div>
          </div>

          <div className="panel" style={{ marginTop: 12 }}>
            <header><h3>Per-fault outcome</h3><span className="muted" style={{ fontSize: 12 }}>fixed / escalated / detected-only / missed, over all trials</span></header>
            <table className="t">
              <thead><tr><th>Fault</th>{SYS.map((s) => <th key={s}>{s}</th>)}</tr></thead>
              <tbody>{faults.map((f) => (
                <tr key={f}>
                  <td className="mono" style={{ fontSize: 12 }}>{f}</td>
                  {SYS.map((s) => {
                    const c = cell(s, f);
                    if (!c) return <td key={s} />;
                    const label = c.bad ? `${c.bad}/${c.n} wrong fix` : c.fixed ? `${c.fixed}/${c.n} fixed` : c.esc ? `${c.esc}/${c.n} escalated` : c.det ? `${c.det}/${c.n} detected` : "missed";
                    const t = c.bad ? "bad" : c.fixed ? "ok" : c.esc ? "warn" : c.det ? "info" : "bad";
                    return <td key={s}><span className={`pill ${t}`}>{label}</span></td>;
                  })}
                </tr>))}
              </tbody>
            </table>
          </div>
        </>
      ) : (
        <div className="panel"><div className="empty" style={{ padding: 60 }}>No benchmark results yet. Run one above (about 1 minute in playbook mode, longer with Gemini).</div></div>
      )}

      <ExtraPanels tick={st?.results?.finished_at} />

      {st?.log?.length > 0 && (
        <div className="panel" style={{ marginTop: 12 }}>
          <header><h3>Run log</h3></header>
          <pre className="code" style={{ border: 0, maxHeight: 260 }}>{st.log.join("\n")}</pre>
        </div>
      )}
    </div>
  );
}

const CLS_LABEL: Record<string, string> = {
  none: "healthy", schema_rename: "rename", type_change: "type change", null_spike: "null spike",
  duplicate_keys: "duplicates", late_arriving: "late data", contract_change: "contract", unclassified: "unknown",
};

function ExtraPanels({ tick }: { tick: unknown }) {
  const x = useFetch<Any>("/api/bench/extra", tick);
  const c = x?.classifier;
  const g = x?.gemini;
  const gs = g?.summary ?? {};
  const pct = (v: number | null | undefined) => (v == null ? "n/a" : `${(v * 100).toFixed(1)}`);
  return (
    <>
      {c && (
        <div className="panel" style={{ marginTop: 12 }}>
          <header><h3>Learned fault classifier vs rules</h3>
            <span className="muted" style={{ fontSize: 12 }}>{c.model} · {c.features} features · {c.n_train} training / {c.n_test} test batches · unit change never seen in training</span></header>
          <table className="t">
            <thead><tr><th>Classifier</th><th className="r">Accuracy (%)</th><th className="r">Macro F1</th><th className="r">Unseen fault flagged (%)</th></tr></thead>
            <tbody>
              {[["Rules", c.rules], ["Learned (gradient-boosted trees + novelty guard)", c.learned], ["Combined (used by the agent)", c.combined]].map(([n, r]: Any) => (
                <tr key={n}><td>{n}</td><td className="r mono">{pct(r?.accuracy)}</td><td className="r mono">{r?.macro_f1?.toFixed(3) ?? "n/a"}</td><td className="r mono">{pct(r?.unknown_flagged)}</td></tr>
              ))}
            </tbody>
          </table>
          <div className="body" style={{ borderTop: "1px solid var(--line)" }}>
            <div className="label" style={{ marginBottom: 8 }}>Recall per class (test set)</div>
            <table className="t">
              <thead><tr><th>Class</th>{c.classes.map((k: string) => <th key={k} className="r">{CLS_LABEL[k] ?? k}</th>)}</tr></thead>
              <tbody>{["rules", "learned", "combined"].map((who) => (
                <tr key={who}><td>{who}</td>{c.classes.map((k: string) => <td key={k} className="r mono">{pct(c.per_class_recall?.[k]?.[who])}</td>)}</tr>
              ))}</tbody>
            </table>
            <div className="faint" style={{ fontSize: 12, marginTop: 8 }}>
              Rules decide first; the model fills in only where the rules give up and its input looks familiar (novelty detector). A confident disagreement sends the incident to a human.
            </div>
          </div>
        </div>
      )}
      {g && (
        <div className="panel" style={{ marginTop: 12 }}>
          <header><h3>Repairs written by Gemini</h3>
            <span className="muted" style={{ fontSize: 12 }}>model {g.model} · {g.trials} trial(s) per fault · patches actually produced by: {(g.generators_used ?? []).join(", ")}</span></header>
          <table className="t">
            <thead><tr><th>Metric</th>{Object.keys(gs).map((k) => <th key={k} className="r">{k}</th>)}</tr></thead>
            <tbody>{METRICS.map((m) => (
              <tr key={m.key}><td>{m.label} <span className="faint">({m.unit})</span></td>
                {Object.keys(gs).map((k) => <td key={k} className="r mono">{gs[k]?.[m.key] == null ? <span className="faint">n/a</span> : m.fmt(gs[k][m.key])}</td>)}</tr>
            ))}</tbody>
          </table>
          <div className="body faint" style={{ borderTop: "1px solid var(--line)", fontSize: 12 }}>
            Free-tier quota limits this run to the two systems that use the LLM. Rows whose patch fell back to the playbook (quota or errors) are counted as they ran; see the per-row engine below.
          </div>
          <table className="t">
            <thead><tr><th>System</th><th>Fault</th><th>Engine</th><th>Deployed</th><th>Correct</th><th>Note</th></tr></thead>
            <tbody>{(g.rows ?? []).map((r: Any, i: number) => (
              <tr key={i}><td className="mono">{r.system}</td><td className="mono" style={{ fontSize: 12 }}>{r.fault}</td><td>{r.generator ?? "–"}</td>
                <td>{r.deployed ? "yes" : "no"}</td><td>{r.deployed ? (r.fixed ? <span className="ok">yes</span> : <span className="bad">no</span>) : "–"}</td>
                <td className="faint" style={{ fontSize: 12 }}>{r.note}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </>
  );
}


