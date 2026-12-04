import { useEffect, useState } from "react";
import { Meter } from "../components/Charts";
import { Diff } from "../components/Diff";
import { ICheck, IDoc, IX } from "../components/Icons";
import { Markdown } from "../components/Markdown";
import { StageRail } from "../components/StageRail";
import { fmtDur, fmtTime, get, human, post, setMode, tone, useFetch, useMode, type Any } from "../store";

export function Incident({ state, args }: { state: Any; args: string[] }) {
  const live = state.incident;
  const list = useFetch<Any[]>("/api/incidents", `${live?.id}:${live?.status}:${live?.closed_at}`);
  const selId = args[0] ?? live?.id ?? list?.[0]?.id;
  const [detail, setDetail] = useState<Any | null>(null);

  const isLive = live && live.id === selId;
  useEffect(() => {
    if (!selId || isLive) return;
    get(`/api/incidents/${selId}`).then(setDetail).catch(() => setDetail(null));
  }, [selId, isLive]);
  const inc = isLive ? live : detail?.id === selId ? detail : null;

  return (
    <div className="page" style={{ maxWidth: "none" }}>
      <div className="grid" style={{ gridTemplateColumns: "264px minmax(0, 1fr)", alignItems: "start" }}>
        <div className="panel" style={{ position: "sticky", top: 0 }}>
          <header><h3>Incidents</h3><span className="spacer" /><span className="faint mono" style={{ fontSize: 11 }}>{list?.length ?? 0}</span></header>
          <div style={{ maxHeight: "calc(100vh - 150px)", overflowY: "auto" }}>
            {(list ?? []).map((i) => (
              <a key={i.id} href={`#/incident/${i.id}`} style={{ textDecoration: "none" }}>
                <div style={{ padding: "9px 14px", borderBottom: "1px solid var(--line)", background: i.id === selId ? "var(--sel)" : undefined }}>
                  <div className="row">
                    <span className="mono" style={{ fontSize: 12, fontWeight: 500 }}>{i.id}</span>
                    <span className="spacer" />
                    <span className={`pill ${tone(i.status)}`}>{human(i.status)}</span>
                  </div>
                  <div style={{ fontSize: 12.5, marginTop: 3 }}>{i.title}</div>
                  <div className="faint" style={{ fontSize: 11, marginTop: 2 }}>
                    {fmtTime(i.opened_at)} · {i.mttr_s != null ? `MTTR ${fmtDur(i.mttr_s)}` : human(i.fault_class)}
                    {i.generator ? ` · ${i.generator}` : ""}
                  </div>
                </div>
              </a>
            ))}
            {!list?.length && <div className="empty">No incidents yet</div>}
          </div>
        </div>

        {inc ? <IncidentDetail inc={inc} state={state} /> : (
          <div className="panel"><div className="empty" style={{ padding: 80 }}>
            Select an incident, or inject a fault from <a href="#/chaos">Fault injection</a> to watch the agent work.
          </div></div>
        )}
      </div>
    </div>
  );
}

function IncidentDetail({ inc, state }: { inc: Any; state: Any }) {
  const [report, setReport] = useState<string | null>(null);
  const [tab, setTab] = useState("signals");
  const [attempt, setAttempt] = useState<number | null>(null);
  const patches: Any[] = inc.patches ?? [];
  const patch = patches[(attempt ?? patches.length) - 1] ?? patches[patches.length - 1];
  const val = patch?.validation;
  const diag = inc.diagnosis;
  const ev = inc.evidence;
  const open = !inc.closed_at;
  const elapsed = (inc.closed_at ?? state.now) - inc.opened_at;
  const awaiting = inc.status === "awaiting_approval" && state.awaiting?.includes(inc.id);
  const canary = inc.canary ?? (state.canary?.incident_id === inc.id ? state.canary : null);

  useEffect(() => setAttempt(null), [inc.id, patches.length]);
  const mode = useMode();
  if (mode === "simple") return <SimpleIncident inc={inc} state={state} patch={patch} val={val} canary={canary} awaiting={awaiting} />;

  return (
    <div className="stack" style={{ gap: 12, minWidth: 0 }}>
      <div className="panel">
        <div className="body" style={{ display: "flex", alignItems: "center", gap: 16, flexWrap: "wrap" }}>
          <div>
            <div className="row" style={{ gap: 10 }}>
              <span className="mono" style={{ fontSize: 13, color: "var(--fg-2)" }}>{inc.id}</span>
              <span className={`pill ${tone(inc.status)}`}><span className={`dot ${open ? "live" : ""}`} />{human(inc.status)}</span>
              {inc.resolution && <span className="pill outline">{inc.resolution}</span>}
              <span className="pill neutral">{inc.severity}</span>
              <span className="pill outline mono">{inc.fault_class}</span>
            </div>
            <div style={{ fontSize: 19, fontWeight: 600, marginTop: 6 }}>{inc.title}</div>
          </div>
          <span className="spacer" />
          <Stat k="Detected after" v={`${inc.time_to_detect_ms?.toFixed(0)} ms`} />
          <Stat k={inc.mttr_s != null ? "Time to repair" : "Elapsed"} v={fmtDur(inc.mttr_s ?? elapsed)} accent={open} />
          <Stat k="Batch" v={`#${inc.batch_id}`} />
          <Stat k="Repair engine" v={inc.mode} />
          {inc.injected && <Stat k="Ground truth (chaos)" v={inc.injected} />}
          {inc.report && <button className="btn" onClick={() => setReport(inc.report)}><IDoc size={14} />Repair report</button>}
        </div>
      </div>

      <StageRail inc={inc} now={state.now} />

      {inc.status === "awaiting_approval" && (
        <div className="callout warn">
          <div className="row" style={{ alignItems: "flex-start", gap: 16 }}>
            <div style={{ flex: 1 }}>
              <div className="label warn">Human escalation · ticket {inc.escalation?.ticket}</div>
              <div style={{ fontWeight: 500, marginTop: 4 }}>{inc.escalation?.reason}</div>
              <div className="muted" style={{ marginTop: 4, fontSize: 12.5 }}>
                {inc.escalation?.candidate_available
                  ? `The agent prepared a candidate patch (“${patch?.summary}”) with validation confidence ${val?.confidence?.toFixed(2)}. Review the diff and validation below. Approving releases it through the same canary rollout.`
                  : "No safe candidate is available; the incident is handed to the on-call engineer."}
              </div>
            </div>
            {awaiting && inc.escalation?.candidate_available && (
              <div className="row">
                <button className="btn danger" onClick={() => post(`/api/incidents/${inc.id}/reject`)}><IX size={13} />Reject</button>
                <button className="btn primary" onClick={() => post(`/api/incidents/${inc.id}/approve`)}><ICheck size={13} />Approve & deploy</button>
              </div>
            )}
          </div>
        </div>
      )}
      {inc.error && <div className="callout bad"><pre className="code">{inc.error}</pre></div>}

      <div className="grid" style={{ gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1.15fr)", alignItems: "start" }}>
        <div className="stack" style={{ gap: 12, minWidth: 0 }}>
          <div className="panel">
            <header><h3>Diagnosis</h3><span className="spacer" />
              {diag && <span className={`pill ${diag.source === "gemini" ? "accent" : "neutral"}`}>{diag.source === "gemini" ? `Gemini · ${diag.latency_s}s` : "rule-based"}</span>}
            </header>
            {diag ? (
              <div className="body stack" style={{ gap: 12 }}>
                <div className="big-q">{diag.root_cause}</div>
                <div className="muted">{diag.explanation}</div>
                <div className="kv">
                  <span>Recommended</span><span>{diag.recommended_action}</span>
                  <span>Origin</span><span className="mono">{diag.origin}</span>
                  <span>Blast radius</span><span className="chips">{diag.blast_radius?.map((b: string) => <span key={b} className="chip">{b}</span>)}</span>
                  <span>Classifier</span>
                  <span>
                    <span className="mono">{inc.classification.fault_class}</span> · confidence {inc.classification.confidence.toFixed(2)}
                    {inc.classification.alternatives?.length > 0 && <span className="faint"> · alt: {inc.classification.alternatives.map((a: Any) => a.fault_class).join(", ")}</span>}
                  </span>
                  {inc.classification.model && <><span>Learned model</span><span>
                    <span className="mono">{inc.classification.model.fault_class}</span> · p = {inc.classification.model.probability}
                    {inc.classification.model.novel ? " · input looks novel" : ""}
                    {inc.classification.source === "model" ? <span className="accent"> · used (rules gave up)</span> : ""}
                    {inc.classification.disagreement ? <span className="warn"> · disagrees with rules → human review</span> : ""}
                  </span></>}
                  {diag.agrees_with_classifier != null && <><span>LLM agrees</span><span>{diag.agrees_with_classifier ? "yes" : "no"}{diag.llm_confidence != null ? ` · ${diag.llm_confidence}` : ""}</span></>}
                </div>
              </div>
            ) : <div className="empty">Building evidence…</div>}
          </div>

          <div className="panel">
            <header>
              <h3>Evidence</h3><span className="spacer" />
              <div className="seg">
                {["signals", "schema", "expectations", "exception", "payload"].map((t) => (
                  <button key={t} className={tab === t ? "on" : ""} onClick={() => setTab(t)}>{t}</button>
                ))}
              </div>
            </header>
            <div className="body tight">
              <Evidence tab={tab} inc={inc} ev={ev} />
            </div>
          </div>

          <div className="panel">
            <header><h3>Retrieved from incident memory</h3><span className="spacer" /><span className="faint" style={{ fontSize: 11.5 }}>{inc.retrieval_mode === "dense" ? "dense embeddings (Gemini) + FAISS, cosine" : "TF-IDF cosine over fault signatures"}</span></header>
            {inc.retrieved?.length ? (
              <table className="t">
                <thead><tr><th>Incident</th><th>Class</th><th>Fix</th><th className="r">Similarity</th></tr></thead>
                <tbody>{inc.retrieved.map((r: Any) => (
                  <tr key={r.memory_id}>
                    <td className="mono">{r.incident_id}</td>
                    <td className="mono" style={{ fontSize: 12 }}>{r.fault_class}</td>
                    <td style={{ fontSize: 12.5 }}>{r.patch_summary}<div className="faint" style={{ fontSize: 11 }}>{r.outcome} · {r.generator}</div></td>
                    <td className="r" style={{ width: 120 }}>
                      <div className="mono" style={{ fontSize: 12 }}>{r.similarity.toFixed(2)}</div>
                      <Meter value={r.similarity} tone="var(--accent)" />
                    </td>
                  </tr>))}
                </tbody>
              </table>
            ) : <div className="empty">{inc.steps?.retrieve?.status === "done" ? "Cold start: no similar incident in memory yet." : "…"}</div>}
          </div>
        </div>

        <div className="stack" style={{ gap: 12, minWidth: 0 }}>
          <div className="panel">
            <header>
              <h3>Repair patch · stg_trips</h3>
              {patches.length > 1 && (
                <div className="seg" style={{ marginLeft: 8 }}>
                  {patches.map((_, i) => (
                    <button key={i} className={(attempt ?? patches.length) === i + 1 ? "on" : ""} onClick={() => setAttempt(i + 1)}>attempt {i + 1}</button>
                  ))}
                </div>
              )}
              <span className="spacer" />
              {patch && <span className={`pill ${patch.generator === "gemini" ? "accent" : patch.generator === "memory" ? "info" : "neutral"}`}>
                {patch.generator === "memory" ? "reused from memory" : patch.generator}{patch.latency_s != null ? ` · ${patch.latency_s.toFixed(1)}s` : ""}
              </span>}
              {inc.version && <span className="pill outline mono">v{inc.version}</span>}
            </header>
            {patch ? (
              <div className="body stack" style={{ gap: 10 }}>
                {patch.ok ? <>
                  <div style={{ fontWeight: 500 }}>{patch.summary}</div>
                  {patch.rationale && <div className="muted" style={{ fontSize: 12.5 }}>{patch.rationale}</div>}
                  {patch.llm_error && <div className="warn" style={{ fontSize: 12 }}>LLM unavailable, fell back to playbook: {patch.llm_error}</div>}
                  <Diff diff={patch.diff} maxHeight={380} />
                </> : <div className="bad">{patch.error}</div>}
              </div>
            ) : <div className="empty">Waiting for diagnosis…</div>}
          </div>

          <div className="panel">
            <header>
              <h3>Shadow validation</h3><span className="spacer" />
              {val && <span className={`pill ${val.verdict === "pass" ? "ok" : "bad"}`}>{val.verdict}</span>}
              {val && <span className="faint mono" style={{ fontSize: 11 }}>sandbox {val.sandbox_wall_s}s</span>}
            </header>
            {val ? (
              <>
                <div className="body" style={{ borderBottom: "1px solid var(--line)" }}>
                  <div className="row" style={{ marginBottom: 8 }}>
                    <span className="label">Confidence</span><span className="spacer" />
                    <span className="mono" style={{ fontSize: 15 }}>{val.confidence.toFixed(2)}</span>
                    <span className="faint mono" style={{ fontSize: 11 }}>threshold {val.threshold.toFixed(2)}</span>
                  </div>
                  <Meter value={val.confidence} threshold={val.threshold} tone={val.verdict === "pass" ? "var(--ok)" : "var(--bad)"} />
                </div>
                {val.checks.map((c: Any) => (
                  <div key={c.id} className="check">
                    {c.passed ? <ICheck className="ok" /> : <IX className="bad" />}
                    <div><div className="lbl">{c.label}</div><div className="det">{c.detail}</div></div>
                    <span className="w">{c.gate ? "gate" : `w ${c.weight.toFixed(2)}`}</span>
                  </div>
                ))}
              </>
            ) : <div className="empty">{inc.steps?.validate?.status === "running" ? "Running candidate in isolated sandbox…" : "Not validated yet"}</div>}
          </div>

          <div className="panel">
            <header>
              <h3>Staged rollout</h3><span className="spacer" />
              {canary && <span className={`pill ${tone(canary.status)}`}>{human(canary.status)}</span>}
            </header>
            <Rollout canary={canary} stages={state.canary_stages} />
            {inc.backfill && (
              <div className="body faint" style={{ borderTop: "1px solid var(--line)", fontSize: 12 }}>
                Backfill: replayed {inc.backfill.partitions} quarantined partition(s), {inc.backfill.rows} rows through the promoted version.
              </div>
            )}
          </div>
        </div>
      </div>

      {report && (
        <div className="modal-bg" onClick={() => setReport(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <header><IDoc /><b>{inc.id}.md</b><span className="faint" style={{ fontSize: 12 }}>auto-generated repair report · data/reports/</span><span className="spacer" />
              <button className="btn sm" onClick={() => setReport(null)}>Close</button></header>
            <div className="body"><Markdown text={report} /></div>
          </div>
        </div>
      )}
    </div>
  );
}

function Stat({ k, v, accent }: { k: string; v: string; accent?: boolean }) {
  return (
    <div className="tb-item" style={{ minWidth: 80 }}>
      <span className="k">{k}</span>
      <span className={`v mono ${accent ? "accent" : ""}`} style={{ fontSize: 14 }}>{v}</span>
    </div>
  );
}

function Rollout({ canary, stages }: { canary: Any; stages: number[] }) {
  const hist: Any[] = canary?.history ?? [];
  return (
    <div className="canary">
      {stages.map((pct, i) => {
        const h = hist.find((x) => x.stage === i);
        const current = canary?.status === "running" && canary.stage_idx === i;
        const st = h ? (h.ok ? "ok" : "bad") : current ? "accent" : "neutral";
        return (
          <div key={pct} className="cs">
            <div className="row"><span className="pct">{pct}%</span><span className="spacer" />
              {h && (h.ok ? <ICheck className="ok" /> : <IX className="bad" />)}
              {current && <span className="dot live accent" />}
            </div>
            <div className="bar"><i style={{ width: `${pct}%`, background: st === "neutral" ? "var(--line-2)" : `var(--${st})` }} /></div>
            <div className="faint" style={{ fontSize: 11.5, minHeight: 32 }}>
              {h ? <>batch #{h.batch_id} · {h.rows} rows<br />{h.detail}</> : current ? "routing traffic…" : "pending"}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function Evidence({ tab, inc, ev }: { tab: string; inc: Any; ev: Any }) {
  if (tab === "signals") {
    return (
      <table className="t">
        <thead><tr><th>Detector</th><th>Signal</th></tr></thead>
        <tbody>{(inc.signals ?? []).map((s: Any, i: number) => (
          <tr key={i}>
            <td className="mono" style={{ fontSize: 12, whiteSpace: "nowrap" }}>{s.kind}</td>
            <td style={{ fontSize: 12.5 }}>
              {s.kind === "job_failure" && <><b>{s.type}</b> in {s.stage}: <span className="mono">{s.message}</span></>}
              {s.kind === "schema_drift" && <>missing <span className="mono">{JSON.stringify(s.missing)}</span> · added <span className="mono">{JSON.stringify(s.added)}</span> · type changed <span className="mono">{JSON.stringify(s.type_changed)}</span></>}
              {s.kind === "expectation" && <><span className="mono">{s.name}</span><div className="faint">{s.detail}</div></>}
              {s.kind === "metric_outlier" && <><span className="mono">{s.metric}</span> = {String(s.value)} vs baseline {s.baseline} (z = {s.z})</>}
              {s.kind === "distribution_drift" && <>KS test on <span className="mono">{s.column}</span>: D = {s.D}, p = {Number(s.p).toExponential(1)}</>}
              {s.kind === "multivariate_outlier" && <>IsolationForest score {s.score}</>}
            </td>
          </tr>))}
        </tbody>
      </table>
    );
  }
  if (!ev) return <div className="empty">Evidence is assembled during diagnosis</div>;
  if (tab === "schema") {
    const d = ev.schema_diff;
    if (!d.drifted) return <div className="empty">Upstream schema matches the contract</div>;
    return (
      <table className="t">
        <thead><tr><th>Column</th><th>Change</th><th>Contract</th><th>Observed</th><th>Sample</th></tr></thead>
        <tbody>
          {d.missing.map((c: string) => <tr key={`m${c}`}><td className="mono">{c}</td><td className="bad">missing</td><td className="mono">{"–"}</td><td>–</td><td /></tr>)}
          {d.added.map((a: Any) => <tr key={`a${a.column}`}><td className="mono">{a.column}</td><td className="warn">new column</td><td>–</td><td className="mono">{a.observed}</td><td className="mono faint">{a.sample.join(", ")}</td></tr>)}
          {d.type_changed.map((t: Any) => <tr key={`t${t.column}`}><td className="mono">{t.column}</td><td className="warn">type change</td><td className="mono">{t.expected}</td><td className="mono">{t.observed}</td><td className="mono faint">{t.sample.join(", ")}</td></tr>)}
        </tbody>
      </table>
    );
  }
  if (tab === "expectations") {
    if (!ev.failed_expectations.length) return <div className="empty">No expectation results (the transform failed before the suite could run)</div>;
    return (
      <table className="t">
        <thead><tr><th>Expectation</th><th>Observed</th><th>Detail</th></tr></thead>
        <tbody>{ev.failed_expectations.map((f: Any) => (
          <tr key={f.name}><td className="mono" style={{ fontSize: 12 }}>{f.name}</td><td className="mono bad">{String(f.observed)}</td><td style={{ fontSize: 12 }}>{f.detail}</td></tr>))}
        </tbody>
      </table>
    );
  }
  if (tab === "exception") {
    if (!ev.exception) return <div className="empty">No exception: this was a silent data-quality failure</div>;
    return <pre className="code" style={{ border: 0, borderRadius: 0 }}>{ev.exception.traceback.join("\n")}</pre>;
  }
  const rows: Any[] = ev.sample_rows ?? [];
  const cols = rows.length ? Object.keys(rows[0]) : [];
  return (
    <div className="scroll-x">
      <table className="t mono" style={{ fontSize: 11.5 }}>
        <thead><tr>{cols.map((c) => <th key={c} style={{ textTransform: "none", letterSpacing: 0 }}>{c}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{cols.map((c) => <td key={c} style={{ whiteSpace: "nowrap" }}>{r[c]}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

function SimpleIncident({ inc, state, patch, val, canary, awaiting }: { inc: Any; state: Any; patch: Any; val: Any; canary: Any; awaiting: boolean }) {
  const [showCode, setShowCode] = useState(false);
  const [report, setReport] = useState<string | null>(null);
  const open = !inc.closed_at;
  const diag = inc.diagnosis;
  const elapsed = (inc.closed_at ?? state.now) - inc.opened_at;
  const canaryText = canary
    ? canary.status === "promoted" ? "Rolled out to all data in stages (1% → 100%), checking health at each step."
      : canary.status === "rolled_back" ? "The rollout showed a problem, so it was undone automatically."
      : `Rolling out gradually: now at ${canary.pct}% of the data.`
    : null;
  const did = !patch ? "Working out the cause…" : !patch.ok ? "Could not produce a fix automatically." :
    `${patch.generator === "memory" ? "Reused a fix it learned earlier" : patch.generator === "gemini" ? "Wrote a fix with Gemini" : "Applied a standard repair"}: ${patch.summary}.`;
  const tested = val ? (val.verdict === "pass"
    ? `Tested it safely on the problem data and on recent good data: passed (${Math.round(val.confidence * 100)}% confidence).`
    : `Safety test did not pass (${Math.round(val.confidence * 100)}% confidence, needs ${Math.round(val.threshold * 100)}%).`) : null;
  const result = inc.status === "resolved"
    ? `Fixed${inc.resolution === "human-approved" ? " after your approval" : " automatically"} in ${fmtDur(inc.mttr_s)}.` +
      (inc.backfill?.rows ? ` ${inc.backfill.rows.toLocaleString()} held-back rows were reprocessed.` : "")
    : inc.status === "awaiting_approval" ? "Waiting for your decision."
    : inc.status === "rejected" ? "Fix rejected. The problem is handed to an engineer."
    : inc.status === "escalated" ? "Handed to an engineer."
    : "In progress…";

  return (
    <div className="stack" style={{ gap: 12, minWidth: 0 }}>
      <div className="panel">
        <div className="body" style={{ display: "flex", alignItems: "center", gap: 18, flexWrap: "wrap" }}>
          <div>
            <div className="row" style={{ gap: 10 }}>
              <span className="mono" style={{ color: "var(--fg-2)" }}>{inc.id}</span>
              <span className={`pill ${tone(inc.status)}`}><span className={`dot ${open ? "live" : ""}`} />{human(inc.status)}</span>
            </div>
            <div style={{ fontSize: 19, fontWeight: 600, marginTop: 6 }}>{inc.title}</div>
          </div>
          <span className="spacer" />
          <Stat k="Noticed in" v={`${(inc.time_to_detect_ms / 1000).toFixed(2)} s`} />
          <Stat k={inc.mttr_s != null ? "Fixed in" : "Open for"} v={fmtDur(inc.mttr_s ?? elapsed)} accent={open} />
          {inc.report && <button className="btn" onClick={() => setReport(inc.report)}><IDoc size={14} />Report</button>}
        </div>
      </div>

      <StageRail inc={inc} now={state.now} compact />

      {inc.status === "awaiting_approval" && (
        <div className="callout warn">
          <div className="row" style={{ alignItems: "flex-start", gap: 16 }}>
            <div style={{ flex: 1 }}>
              <div style={{ fontWeight: 600 }}>The agent is asking for your decision</div>
              <div className="muted" style={{ marginTop: 4 }}>{inc.escalation?.reason}</div>
              {inc.escalation?.candidate_available && <div className="muted" style={{ marginTop: 4 }}>
                Proposed fix: <b>{patch?.summary}</b>. Approving rolls it out gradually and undoes it automatically if anything looks wrong.
              </div>}
            </div>
            {awaiting && inc.escalation?.candidate_available && (
              <div className="row">
                <button className="btn danger" onClick={() => post(`/api/incidents/${inc.id}/reject`)}><IX size={13} />Reject</button>
                <button className="btn primary" onClick={() => post(`/api/incidents/${inc.id}/approve`)}><ICheck size={13} />Approve fix</button>
              </div>
            )}
          </div>
        </div>
      )}

      <div className="panel">
        <div style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))" }}>
          <div className="mod">
            <div className="label">What went wrong</div>
            <div style={{ marginTop: 8, fontWeight: 500 }}>{diag?.root_cause ?? "Investigating…"}</div>
            {diag && <div className="muted" style={{ marginTop: 6, fontSize: 12.5 }}>Affects: {diag.blast_radius?.join(", ")}</div>}
          </div>
          <div className="mod">
            <div className="label">What the agent did</div>
            <div style={{ marginTop: 8 }}>{did}</div>
            {tested && <div className="muted" style={{ marginTop: 6, fontSize: 12.5 }}>{tested}</div>}
            {canaryText && <div className="muted" style={{ marginTop: 6, fontSize: 12.5 }}>{canaryText}</div>}
          </div>
          <div className="mod" style={{ borderRight: 0 }}>
            <div className="label">Result</div>
            <div style={{ marginTop: 8, fontWeight: 500 }} className={inc.status === "resolved" ? "ok" : inc.status === "awaiting_approval" ? "warn" : ""}>{result}</div>
          </div>
        </div>
      </div>

      {patch?.ok && (
        <div className="panel">
          <header>
            <h3>Code change</h3><span className="spacer" />
            <button className="btn sm" onClick={() => setShowCode(!showCode)}>{showCode ? "Hide" : "Show"}</button>
          </header>
          {showCode && <div className="body"><Diff diff={patch.diff} maxHeight={360} /></div>}
        </div>
      )}
      <div className="faint" style={{ fontSize: 12 }}>
        Want the evidence, safety checks and rollout details? <a href="#" onClick={(e) => { e.preventDefault(); setMode("expert"); }}>Switch to Expert view</a>.
      </div>

      {report && (
        <div className="modal-bg" onClick={() => setReport(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <header><IDoc /><b>{inc.id} report</b><span className="spacer" /><button className="btn sm" onClick={() => setReport(null)}>Close</button></header>
            <div className="body"><Markdown text={report} /></div>
          </div>
        </div>
      )}
    </div>
  );
}


