import { Heartbeat, LineChart, StackBars } from "../components/Charts";
import { EventLog } from "../components/EventLog";
import { IArrow } from "../components/Icons";
import { Lineage } from "../components/Lineage";
import { StageRail } from "../components/StageRail";
import { currentStep } from "../components/Lineage";
import { fmtDur, fmtInt, human, tone, useMode, useStore, type Any } from "../store";

export function Operations({ state }: { state: Any }) {
  const mode = useMode();
  if (mode === "simple") return <SimpleOverview state={state} />;
  return <ExpertOperations state={state} />;
}

const STEP_TEXT: Record<string, string> = {
  detect: "has detected a problem", diagnose: "is working out the cause", retrieve: "is checking past fixes",
  generate: "is writing a fix", validate: "is testing the fix safely", deploy: "is rolling out the fix",
  learn: "is recording what it learned",
};

function SimpleOverview({ state }: { state: Any }) {
  const { events } = useStore();
  const k = state.kpis;
  const m: Any[] = state.metrics.slice(-60);
  const inc = state.incident;
  const active = inc && !inc.closed_at;
  const waiting = inc?.status === "awaiting_approval";
  const healthy = state.pipeline.last_run?.status === "healthy";

  const banner = !state.warmed
    ? { tone: "info", title: "Starting up", text: "Learning what normal data looks like. This takes a few seconds." }
    : waiting
      ? { tone: "warn", title: "Your approval is needed", text: `${inc.id}: ${inc.escalation?.reason ?? "the agent needs a decision."}` }
      : active
        ? { tone: "accent", title: `Fixing ${inc.id}: ${inc.title}`, text: `The agent ${STEP_TEXT[currentStep(inc)] ?? currentStep(inc)}. Bad data is held back until the fix is live.` }
        : healthy
          ? { tone: "ok", title: "Everything is running normally", text: inc ? `Last incident ${inc.id} was ${human(inc.status)}${inc.mttr_s != null ? ` in ${fmtDur(inc.mttr_s)}` : ""}.` : "No incidents so far." }
          : { tone: "warn", title: "Pipeline degraded", text: "Some data is being held back." };

  return (
    <div className="page" style={{ maxWidth: 1320 }}>
      <div className={`callout ${banner.tone === "warn" ? "warn" : ""}`}
        style={{ display: "flex", alignItems: "center", gap: 16, padding: "16px 18px", marginBottom: 14,
                 background: `var(--${banner.tone === "accent" ? "accent" : banner.tone}-dim)`, borderColor: "transparent" }}>
        <span className={`dot ${banner.tone} ${active || !state.warmed ? "live" : ""}`} style={{ width: 10, height: 10, color: `var(--${banner.tone})` }} />
        <div style={{ flex: 1 }}>
          <div style={{ fontSize: 16, fontWeight: 600 }}>{banner.title}</div>
          <div className="muted" style={{ marginTop: 2 }}>{banner.text}</div>
        </div>
        {inc && <a className={`btn ${waiting ? "primary" : ""}`} href={`#/incident/${inc.id}`}>{waiting ? "Review" : "View incident"} <IArrow size={12} /></a>}
      </div>

      <div className="kpis" style={{ gridTemplateColumns: "repeat(4, minmax(0, 1fr))" }}>
        <Kpi k="Data availability" v={`${k.availability.toFixed(1)}`} unit="%" s="share of batches delivered cleanly" />
        <Kpi k="Incidents" v={fmtInt(k.incidents)} s={`${k.resolved} fixed · ${k.escalated} needed a person`} />
        <Kpi k="Average fix time" v={k.mttr_s != null ? fmtDur(k.mttr_s) : "–"} s="from detection to fix live" />
        <Kpi k="Rows on hold" v={fmtInt(state.quarantine.rows)} s="kept out of reports until fixed" tone={state.quarantine.rows ? "warn" : undefined} />
      </div>

      <div className="panel" style={{ marginTop: 12 }}>
        <header><h3>Pipeline</h3><span className="muted" style={{ fontSize: 12 }}>data flows left to right; red means a step is failing</span></header>
        <div className="body" style={{ paddingTop: 6, paddingBottom: 10 }}><Lineage state={state} /></div>
      </div>

      <div className="grid" style={{ gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1fr)", marginTop: 12, alignItems: "start" }}>
        <div className="panel">
          <header><h3>Data received</h3>
            <span className="legend" style={{ marginLeft: 8 }}><span><i style={{ background: "var(--fg-3)" }} />delivered</span><span><i style={{ background: "var(--warn)" }} />on hold</span></span>
          </header>
          <div className="body">
            <StackBars rows={m.map((r) => ({ a: r.loaded_rows ?? 0, b: r.quarantined_rows ?? 0 }))} colors={["var(--fg-3)", "var(--warn)"]} height={140} />
            <div className="faint" style={{ fontSize: 11.5, marginTop: 4 }}>rows per batch, last {m.length} batches</div>
          </div>
        </div>
        <div className="panel">
          <header><h3>Recent activity</h3><span className="muted" style={{ fontSize: 12 }}>incidents, fixes and actions</span></header>
          <EventLog events={events} height={176} compact />
        </div>
      </div>
    </div>
  );
}

function ExpertOperations({ state }: { state: Any }) {
  const { events } = useStore();
  const k = state.kpis;
  const m: Any[] = state.metrics.slice(-90);
  const bad = m.map((r) => r.status !== "healthy");
  const canary = m.map((r) => r.canary_pct ?? 0);
  const inc = state.incident;
  const active = inc && !inc.closed_at;
  const last = m[m.length - 1] ?? {};

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Overview</h1>
          <p>Continuous monitoring of the <span className="mono">trips_feed → ops_dashboard</span> pipeline.
            Every micro-batch is profiled, checked against its data contract and scored by three detectors.</p>
        </div>
      </div>

      <div className="kpis">
        <Kpi k="Data availability" v={`${k.availability.toFixed(1)}`} unit="%" s={`${fmtInt(k.batches)} batches this session`} />
        <Kpi k="Rows loaded" v={fmtInt(k.rows_loaded)} s={`of ${fmtInt(k.rows_in)} received`} />
        <Kpi k="Quarantined" v={fmtInt(state.quarantine.rows)} s={`${fmtInt(k.rows_quarantined)} total held back`} tone={state.quarantine.rows ? "warn" : undefined} />
        <Kpi k="Incidents" v={fmtInt(k.incidents)} s={`${k.autonomous ?? 0} autonomous · ${k.escalated} escalated`} />
        <Kpi k="Mean time to repair" v={k.mttr_s != null ? k.mttr_s.toFixed(1) : "–"} unit={k.mttr_s != null ? "s" : ""} s="detection → 100% rollout" />
        <Kpi k="Mean time to detect" v={k.ttd_ms != null ? k.ttd_ms.toFixed(0) : "–"} unit={k.ttd_ms != null ? "ms" : ""} s="after batch arrival" />
        <Kpi k="Incident memory" v={fmtInt(k.memory)} s="incident-fix pairs stored" />
      </div>

      <div className="panel" style={{ marginTop: 12 }}>
        <header>
          <h3>Pipeline lineage</h3>
          <span className="muted" style={{ fontSize: 12 }}>live state of the last run · batch #{state.pipeline.last_run?.batch_id}</span>
          <span className="spacer" />
          <div className="legend">
            <span><i style={{ background: "var(--ok)" }} />flowing</span>
            <span><i style={{ background: "var(--warn)" }} />stale / warning</span>
            <span><i style={{ background: "var(--bad)" }} />failed</span>
            <span><i style={{ background: "var(--accent)" }} />agent / canary</span>
          </div>
        </header>
        <div className="body" style={{ paddingTop: 6, paddingBottom: 4 }}>
          <Lineage state={state} />
        </div>
        <div style={{ padding: "0 14px 12px" }}>
          <div className="row" style={{ marginBottom: 5 }}>
            <span className="label">Batch heartbeat</span>
            <span className="faint" style={{ fontSize: 11 }}>last {m.length} batches · tall = canary routing</span>
          </div>
          <Heartbeat rows={m} />
        </div>
      </div>

      <div className="grid" style={{ gridTemplateColumns: "minmax(0, 1fr) 440px", marginTop: 12 }}>
        <div className="panel">
          <header><h3>Telemetry</h3><span className="muted" style={{ fontSize: 12 }}>shaded = unhealthy batch</span></header>
          <div className="charts">
            <div className="chart-card">
              <div className="h"><span className="label">Volume per batch</span>
                <span className="legend" style={{ marginLeft: 8 }}><span><i style={{ background: "var(--fg-3)" }} />loaded</span><span><i style={{ background: "var(--warn)" }} />quarantined</span></span>
                <span className="v">{fmtInt(last.raw_rows)}</span></div>
              <StackBars rows={m.map((r) => ({ a: r.loaded_rows ?? 0, b: r.quarantined_rows ?? 0 }))} colors={["var(--fg-3)", "var(--warn)"]} />
            </div>
            <div className="chart-card">
              <div className="h"><span className="label">Row retention</span><span className="v">{last.retention?.toFixed(3) ?? "–"}</span></div>
              <LineChart series={[{ values: m.map((r) => r.retention), color: "var(--info)", area: true }]} min={0.5} max={1.2}
                threshold={{ value: 0.98, label: "min 0.98" }} bad={bad} canary={canary} />
            </div>
            <div className="chart-card">
              <div className="h"><span className="label">Null rate</span>
                <span className="legend" style={{ marginLeft: 8 }}><span><i style={{ background: "var(--bad)" }} />passenger_count</span><span><i style={{ background: "var(--accent)" }} />payment_method</span></span>
                <span className="v">{((last.null_passenger_count ?? 0) * 100).toFixed(1)}%</span></div>
              <LineChart series={[{ values: m.map((r) => r.null_passenger_count), color: "var(--bad)" },
                                  { values: m.map((r) => r.null_payment_method), color: "var(--accent)", dash: "4 3" }]}
                min={0} max={1} threshold={{ value: 0.01, label: "max 1%" }} bad={bad} format={(v) => `${Math.round(v * 100)}%`} />
            </div>
            <div className="chart-card">
              <div className="h"><span className="label">Anomaly score</span>
                <span className="legend" style={{ marginLeft: 8 }}><span><i style={{ background: "var(--fg-1)" }} />IsolationForest</span></span>
                <span className="v">{last.anomaly_score?.toFixed(3) ?? "–"}</span></div>
              <LineChart series={[{ values: m.map((r) => r.anomaly_score), color: "var(--fg-1)" }]}
                threshold={{ value: 0.12, label: "outlier" }} bad={bad} format={(v) => v.toFixed(2)} />
            </div>
            <div className="chart-card">
              <div className="h"><span className="label">Median fare (staged)</span><span className="v">${last.fare_median?.toFixed(2) ?? "–"}</span></div>
              <LineChart series={[{ values: m.map((r) => r.fare_median), color: "var(--ok)" }]} bad={bad} />
            </div>
            <div className="chart-card">
              <div className="h"><span className="label">Transform latency</span><span className="v">{last.stg_ms?.toFixed(1) ?? "–"} ms</span></div>
              <LineChart series={[{ values: m.map((r) => r.stg_ms), color: "var(--fg-2)" }]} min={0} bad={bad} format={(v) => `${v.toFixed(0)}`} />
            </div>
          </div>
        </div>

        <div className="stack" style={{ gap: 12 }}>
          <div className="panel">
            <header>
              <h3>{active ? "Active incident" : "Last incident"}</h3>
              <span className="spacer" />
              {inc && <a className="btn sm" href={`#/incident/${inc.id}`}>Open <IArrow size={12} /></a>}
            </header>
            {inc ? (
              <div className="body stack" style={{ gap: 10 }}>
                <div className="row">
                  <span className="mono" style={{ fontWeight: 500 }}>{inc.id}</span>
                  <span>{inc.title}</span>
                  <span className="spacer" />
                  <span className={`pill ${tone(inc.status)}`}>{human(inc.status)}</span>
                </div>
                <StageRail inc={inc} now={state.now} compact />
                <div className="muted" style={{ fontSize: 12.5 }}>
                  {inc.diagnosis?.root_cause ?? "Diagnosing…"}
                </div>
                <div className="row faint" style={{ fontSize: 11.5 }}>
                  <span>detected in {inc.time_to_detect_ms?.toFixed(0)} ms</span>
                  <span>·</span>
                  <span>{inc.mttr_s != null ? `repaired in ${fmtDur(inc.mttr_s)}` : inc.closed_at ? "closed" : `open ${fmtDur(state.now - inc.opened_at)}`}</span>
                  {inc.injected && <><span>·</span><span>ground truth: {inc.injected}</span></>}
                </div>
              </div>
            ) : (
              <div className="empty">No incidents yet. Inject a fault from <a href="#/chaos">Fault injection</a>.</div>
            )}
          </div>

          <div className="panel" style={{ flex: 1 }}>
            <header><h3>Event stream</h3><span className="muted" style={{ fontSize: 12 }}>telemetry · agent · deployer</span></header>
            <EventLog events={events} height={420} />
          </div>
        </div>
      </div>
    </div>
  );
}

function Kpi({ k, v, unit, s, tone: t }: { k: string; v: string; unit?: string; s: string; tone?: string }) {
  return (
    <div className="kpi">
      <div className="label">{k}</div>
      <div className={`v num ${t ?? ""}`}>{v}{unit && <small>{unit}</small>}</div>
      <div className="s">{s}</div>
    </div>
  );
}


