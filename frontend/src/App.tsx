import { useEffect, useState } from "react";
import { IArch, IBook, IChaos, IDeploy, IEval, IIncident, IMemory, IMoon, IOps, IPause, IPlay, ISun, Mark } from "./components/Icons";
import { currentStep } from "./components/Lineage";
import { human, post, setMode, tone, useHash, useMode, useStore } from "./store";
import { Operations } from "./views/Operations";
import { Incident } from "./views/Incident";
import { Chaos } from "./views/Chaos";
import { Memory } from "./views/Memory";
import { Deployments } from "./views/Deployments";
import { Evaluation } from "./views/Evaluation";
import { Architecture } from "./views/Architecture";
import { Manual } from "./views/Manual";

type NavItem = readonly [string, string, typeof IOps];
const GROUPS: [string, NavItem[]][] = [
  ["Monitor", [["ops", "Overview", IOps], ["incident", "Incidents", IIncident]]],
  ["Operate", [["chaos", "Test faults", IChaos], ["deploy", "Code versions", IDeploy], ["memory", "Learned fixes", IMemory]]],
  ["Analyse", [["eval", "Evaluation", IEval], ["arch", "Architecture", IArch]]],
  ["Help", [["manual", "User manual", IBook]]],
];

const SPEEDS: [string, number][] = [["0.5×", 5], ["1×", 2.5], ["2×", 1.25]];

export function App() {
  const { state, connected } = useStore();
  const mode = useMode();
  const [route, ...rest] = useHash();
  const [theme, setTheme] = useState(document.documentElement.dataset.theme ?? "dark");

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("shpa-theme", theme); } catch { /* ignore */ }
  }, [theme]);

  if (!state) {
    return (
      <div style={{ display: "grid", placeItems: "center", height: "100vh" }}>
        <div className="stack" style={{ alignItems: "center", gap: 12 }}>
          <Mark size={34} />
          <div className="muted">{connected ? "Loading…" : "Connecting to the agent on port 8000…"}</div>
        </div>
      </div>
    );
  }

  const inc = state.incident;
  const active = inc && !inc.closed_at;
  const waiting = inc?.status === "awaiting_approval";
  const last = state.pipeline.last_run;
  const pTone = !state.warmed ? "info" : waiting ? "warn" : active ? "bad" : tone(last?.status);
  const pText = !state.warmed ? "Starting up"
    : waiting ? `${inc.id} needs your approval`
    : active ? `${inc.id} · agent ${currentStep(inc)}`
    : last?.status === "healthy" ? "All systems healthy" : `Pipeline ${human(last?.status)}`;

  const View = { ops: Operations, incident: Incident, chaos: Chaos, memory: Memory, deploy: Deployments,
                 eval: Evaluation, arch: Architecture, manual: Manual }[route] ?? Operations;

  return (
    <div className="shell">
      <div className="brand">
        <Mark />
        <div>
          <b>SHPA</b>
          <small>Self-healing pipeline</small>
        </div>
      </div>

      <header className="topbar">
        <a href={active ? `#/incident/${inc.id}` : "#/ops"} className={`pill ${pTone}`} style={{ height: 26, padding: "0 10px", textDecoration: "none", fontSize: 12 }}>
          <span className={`dot ${active || !state.warmed ? "live" : ""}`} />{pText}
        </a>
        <div className="sep" />
        <div className="tb-item">
          <span className="k">Pipeline time</span>
          <span className="v mono">{state.sim_time ? state.sim_time.replace("T", " ").slice(0, 16) : "–"}</span>
        </div>
        <div className="tb-item">
          <span className="k">Data source</span>
          <span className="v">{state.source?.source === "nyc-tlc" ? <>NYC TLC <span className="muted mono" style={{ fontSize: 11.5 }}>{state.source.file}</span></> : "Synthetic (TLC schema)"}</span>
        </div>
        <div className="tb-item">
          <span className="k">Repair engine</span>
          <span className="v">{state.llm.enabled ? <span className="accent">Gemini AI</span> : "Offline playbook"}</span>
        </div>
        {mode === "expert" && <>
          <div className="tb-item">
            <span className="k">Batch</span>
            <span className="v mono">#{last?.batch_id ?? "–"} · {state.tick_seconds}s</span>
          </div>
          <div className="tb-item">
            <span className="k">stg_trips</span>
            <span className="v mono">v{state.pipeline.stable_version}{state.canary?.status === "running" ? ` → v${state.canary.version} @ ${state.canary.pct}%` : ""}</span>
          </div>
        </>}
        <span className="spacer" />
        {!connected && <span className="pill bad"><span className="dot" />disconnected</span>}
        <div className="seg" title="Simple view hides technical detail">
          <button className={mode === "simple" ? "on" : ""} onClick={() => setMode("simple")}>Simple</button>
          <button className={mode === "expert" ? "on" : ""} onClick={() => setMode("expert")}>Expert</button>
        </div>
        {mode === "expert" && (
          <div className="seg" title="Pipeline speed">
            {SPEEDS.map(([l, v]) => (
              <button key={l} className={state.tick_seconds === v ? "on" : ""} onClick={() => post(`/api/control/speed?value=${v}`)}>{l}</button>
            ))}
          </div>
        )}
        <button className="btn sm" onClick={() => post(`/api/control/${state.paused ? "resume" : "pause"}`)}>
          {state.paused ? <IPlay size={13} /> : <IPause size={13} />}{state.paused ? "Resume" : "Pause"}
        </button>
        <button className="btn sm ghost" title="Toggle light / dark" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
          {theme === "dark" ? <ISun size={14} /> : <IMoon size={14} />}
        </button>
      </header>

      <nav className="nav">
        {GROUPS.map(([g, items]) => (
          <div key={g} style={{ display: "contents" }}>
            <div className="group">{g}</div>
            {items.map(([k, label, Ico]) => (
              <a key={k} href={`#/${k}`} className={route === k ? "on" : ""}>
                <Ico />{label}
                {k === "incident" && active && <span className="badge">{waiting ? "!" : "1"}</span>}
              </a>
            ))}
          </div>
        ))}
      </nav>

      <main className="main">
        <View state={state} args={rest} />
      </main>
    </div>
  );
}


