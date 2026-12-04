import type { Any } from "../store";

const MODULES = [
  { id: "M1", name: "Ingestion & telemetry",
    demo: "Synthetic feed or replay of real NYC TLC parquet files, ingest + raw lake archive, event bus with JSONL log, run store.",
    next: "Kafka + Filebeat streams from Airflow / dbt runs; PostgreSQL incident store.",
    files: "pipeline/source.py · pipeline/tlc.py · pipeline/runner.py · events.py" },
  { id: "M2", name: "Detection & classification",
    demo: "11-expectation contract, z-scores, KS drift, IsolationForest; rules + learned gradient-boosted classifier with a novelty guard.",
    next: "Great Expectations / TFDV suites; PyOD ensemble; train on real incidents.",
    files: "pipeline/contract.py · agent/detector.py · agent/learned.py" },
  { id: "M3", name: "Diagnosis & retrieval",
    demo: "Evidence bundle (exception, schema diff, lineage, blast radius) + Gemini hypothesis; RAG memory: Gemini embeddings + FAISS.",
    next: "Lineage from dbt manifest / OpenLineage; retrieval quality study.",
    files: "agent/diagnoser.py · agent/memory.py" },
  { id: "M4", name: "Repair generation",
    demo: "Gemini patches with retrieved fixes as examples, validator-feedback retry, exact-recurrence reuse, quota-aware playbook fallback.",
    next: "Larger LLM benchmark (paid quota); SQL / dbt-model patches; fine-tuning on the incident corpus.",
    files: "agent/generator.py · agent/llm.py" },
  { id: "M5", name: "Shadow validation",
    demo: "AST policy check, isolated subprocess sandbox, differential test on known-good history, confidence gate.",
    next: "Docker-isolated executor; property-based tests; full-volume performance budgets.",
    files: "agent/sandbox.py · agent/validator.py" },
  { id: "M6", name: "Deployment, memory & dashboard",
    demo: "Hash-partition canary 1 → 10 → 50 → 100% with auto-rollback, quarantine + backfill, version registry, reports, console.",
    next: "Fix delivery as GitHub PRs; Argo Rollouts / K8s canary; Jira / PagerDuty escalation.",
    files: "agent/deployer.py · agent/reporter.py · frontend/" },
];

const STANDINS: [string, string, string][] = [
  ["Apache Kafka + Filebeat", "In-process event bus + JSONL log", "same publish/subscribe interface"],
  ["PostgreSQL", "SQLite", "same tables; swap the connection"],
  ["S3 / MinIO", "Local raw lake (data/lake)", "raw archive + quarantine"],
  ["Airflow + dbt", "Python DAG runner + DuckDB", "stages map 1:1 to tasks/models"],
  ["Great Expectations", "Expectation suite in GE vocabulary", "names port directly to a GE suite"],
  ["Pinecone / FAISS", "FAISS + Gemini embeddings (implemented)", "TF-IDF fallback when offline"],
  ["Docker sandbox", "Isolated python -I subprocess", "restricted builtins, import whitelist, timeout"],
  ["Kubernetes + ArgoCD", "Canary controller over hash partitions", "same stage gates and rollback"],
  ["Streamlit", "React operator console", "WebSocket live stream"],
];

const ROADMAP: [string, string, string][] = [
  ["Closed loop: detect → diagnose → fix → validate → deploy → learn", "done", "Working end-to-end on 6 fault classes"],
  ["Human escalation for unclassified / low-confidence faults", "done", "Approve / reject gate in the console"],
  ["Fault-injection benchmark vs B1–B3 baselines", "done", "Evaluation page; numbers are measured"],
  ["LLM repair generation (Gemini)", "done", "Quota-aware; playbook fallback when offline"],
  ["RAG over incident memory with embeddings + vector DB", "done", "Gemini embeddings + FAISS; TF-IDF fallback"],
  ["Learned failure classifier", "done", "Gradient-boosted trees + novelty guard, combined with rules"],
  ["Replay of real NYC TLC trip data", "done", "SHPA_SOURCE=tlc:<parquet>; contract-domain filtering"],
  ["Benchmark with Gemini as repair engine", "partial", "Free-tier quota (20 requests/day) limits trials"],
  ["Real orchestrator integration (Airflow + dbt) and Kafka telemetry", "next", "Adapters for run metadata and logs"],
  ["Great Expectations / TFDV suites; PyOD ensemble", "next", "Replace hand-written suite and detectors"],
  ["Fine-tuning a code model on incident-fix pairs", "later", "Stretch; only if data volume justifies it"],
  ["Knowledge graph of incidents (Neo4j)", "later", "Stretch goal"],
  ["Multi-agent CrewAI / AutoGen", "dropped", "A single LangGraph agent covers the sequential loop"],
];

export function Architecture({ state }: { state: Any }) {
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Architecture & roadmap</h1>
          <p>How the system is built: what is implemented now, which production components are replaced by lightweight
            stand-ins, and what comes next.</p>
        </div>
      </div>

      <div className="panel">
        <header><h3>Agent loop (LangGraph state machine)</h3><span className="muted" style={{ fontSize: 12 }}>shpa/agent/graph.py</span></header>
        <div className="body"><AgentGraph inc={state.incident} /></div>
      </div>

      <div className="panel" style={{ marginTop: 12 }}>
        <header><h3>Modules</h3></header>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))" }}>
          {MODULES.map((m) => (
            <div key={m.id} className="mod">
              <div className="row"><span className="mono accent" style={{ fontWeight: 600 }}>{m.id}</span><h4>{m.name}</h4></div>
              <div style={{ marginTop: 8, fontSize: 12.5 }}><span className="pill ok" style={{ marginRight: 6 }}>demo</span>{m.demo}</div>
              <div style={{ marginTop: 6, fontSize: 12.5 }} className="muted"><span className="pill info" style={{ marginRight: 6 }}>next</span>{m.next}</div>
              <div className="mono faint" style={{ marginTop: 8, fontSize: 11 }}>{m.files}</div>
            </div>
          ))}
        </div>
      </div>

      <div className="grid" style={{ gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1fr)", marginTop: 12, alignItems: "start" }}>
        <div className="panel">
          <header><h3>Production component → current stand-in</h3></header>
          <table className="t">
            <thead><tr><th>Production design</th><th>In this demo</th><th>Notes</th></tr></thead>
            <tbody>{STANDINS.map(([a, b, c]) => <tr key={a}><td>{a}</td><td className="mono" style={{ fontSize: 12 }}>{b}</td><td className="faint" style={{ fontSize: 12 }}>{c}</td></tr>)}</tbody>
          </table>
        </div>
        <div className="panel">
          <header><h3>Roadmap</h3></header>
          <table className="t">
            <tbody>{ROADMAP.map(([a, s, c]) => (
              <tr key={a}>
                <td style={{ width: 80 }}><span className={`pill ${s === "done" ? "ok" : s === "partial" ? "warn" : s === "next" ? "info" : s === "later" ? "neutral" : "outline"}`}>{s}</span></td>
                <td>{a}<div className="faint" style={{ fontSize: 11.5 }}>{c}</div></td>
              </tr>))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function AgentGraph({ inc }: { inc: Any }) {
  const W = 980, H = 210;
  const xs = [40, 165, 290, 415, 540, 690, 840];
  const names = ["detect", "diagnose", "retrieve", "generate", "validate", "deploy", "learn"];
  const y = 60, w = 100, h = 40;
  const esc = { x: 615, y: 150 };
  const st = (n: string) => inc?.steps?.[n]?.status ?? "pending";
  const color = (n: string) => {
    const s = st(n);
    return s === "done" ? "var(--ok)" : s === "running" ? "var(--accent)" : s === "failed" ? "var(--bad)" : s === "blocked" ? "var(--warn)" : "var(--line-2)";
  };
  return (
    <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", maxWidth: W, display: "block" }}>
      <defs>
        <marker id="ar" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
          <path d="M0,0 L8,4 L0,8 z" fill="var(--fg-3)" />
        </marker>
      </defs>
      {names.slice(0, -1).map((n, i) => (
        <line key={n} x1={xs[i] + w} y1={y + h / 2} x2={xs[i + 1] - 4} y2={y + h / 2} stroke="var(--fg-3)" markerEnd="url(#ar)" />
      ))}
      {/* refine loop validate -> generate */}
      <path d={`M${xs[4] + 30},${y} C${xs[4] + 20},${y - 42} ${xs[3] + 70},${y - 42} ${xs[3] + 60},${y - 4}`} fill="none" stroke="var(--accent)" strokeDasharray="4 3" markerEnd="url(#ar)" />
      <text x={(xs[3] + xs[4]) / 2 + 50} y={y - 36} textAnchor="middle" style={{ fill: "var(--accent)", font: "11px var(--sans)" }}>refine with validator feedback (LLM, ≤ 2 tries)</text>
      {/* validate -> escalate, deploy -> escalate (rollback), escalate -> deploy, escalate -> learn */}
      <path d={`M${xs[4] + w / 2},${y + h} L${esc.x + 10},${esc.y - 4}`} stroke="var(--warn)" fill="none" markerEnd="url(#ar)" />
      <path d={`M${xs[5] + 20},${y + h} L${esc.x + 70},${esc.y - 4}`} stroke="var(--bad)" fill="none" strokeDasharray="4 3" markerEnd="url(#ar)" />
      <path d={`M${esc.x + 100},${esc.y + 4} C${xs[6] - 20},${esc.y + 6} ${xs[6] + 20},${y + h + 30} ${xs[6] + w / 2},${y + h + 4}`} stroke="var(--fg-3)" fill="none" markerEnd="url(#ar)" />
      <text x={xs[4] - 10} y={esc.y - 8} textAnchor="end" style={{ fill: "var(--warn)", font: "11px var(--sans)" }}>fail · unclassified</text>
      <text x={xs[5] + 52} y={y + h + 34} style={{ fill: "var(--bad)", font: "11px var(--sans)" }}>rolled back</text>
      <text x={xs[6] + 6} y={esc.y + 30} style={{ fill: "var(--fg-3)", font: "11px var(--sans)" }}>approve → deploy · reject → learn</text>
      {names.map((n, i) => (
        <g key={n} transform={`translate(${xs[i]},${y})`}>
          <rect width={w} height={h} rx={3} fill="var(--bg-2)" stroke={color(n)} strokeWidth={st(n) === "pending" ? 1 : 1.6} />
          <text x={w / 2} y={h / 2 + 4} textAnchor="middle" style={{ fill: "var(--fg)", font: "500 12px var(--mono)" }}>{n}</text>
        </g>
      ))}
      <g transform={`translate(${esc.x},${esc.y - 4})`}>
        <rect width={110} height={36} rx={3} fill="var(--warn-dim)" stroke="var(--warn)" />
        <text x={55} y={22} textAnchor="middle" style={{ fill: "var(--warn)", font: "500 12px var(--mono)" }}>escalate</text>
      </g>
      <text x={xs[0]} y={y + h + 24} style={{ fill: "var(--fg-3)", font: "11px var(--sans)" }}>M2</text>
      <text x={xs[1]} y={y + h + 24} style={{ fill: "var(--fg-3)", font: "11px var(--sans)" }}>M3</text>
      <text x={xs[2]} y={y + h + 24} style={{ fill: "var(--fg-3)", font: "11px var(--sans)" }}>M3</text>
      <text x={xs[3]} y={y + h + 24} style={{ fill: "var(--fg-3)", font: "11px var(--sans)" }}>M4</text>
      <text x={xs[4]} y={y + h + 24} style={{ fill: "var(--fg-3)", font: "11px var(--sans)" }}>M5</text>
      <text x={xs[5]} y={y - 10} style={{ fill: "var(--fg-3)", font: "11px var(--sans)" }}>M6</text>
      <text x={xs[6]} y={y - 10} style={{ fill: "var(--fg-3)", font: "11px var(--sans)" }}>M6</text>
    </svg>
  );
}


