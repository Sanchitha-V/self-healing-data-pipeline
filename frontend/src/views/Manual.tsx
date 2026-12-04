import { useEffect, type ReactNode } from "react";
import type { Any } from "../store";

interface Section { id: string; title: string; body: ReactNode }

const K = ({ children }: { children: ReactNode }) => <span className="kbd">{children}</span>;

const SECTIONS: Section[] = [
  {
    id: "what", title: "What this tool does",
    body: <>
      <p>SHPA watches a data pipeline around the clock. Every few seconds a new batch of trip records arrives, is
        cleaned, checked and loaded into the reporting tables. When something goes wrong (for example the data source renames a
        column or starts sending duplicates), the agent:</p>
      <ol>
        <li><b>Notices</b> the problem, usually within a fraction of a second.</li>
        <li><b>Works out the cause</b> from the error, the data itself and how the pipeline is connected.</li>
        <li><b>Writes a fix</b> to the pipeline code, using fixes it has learned before.</li>
        <li><b>Tests the fix safely</b> in an isolated sandbox, on the bad data and on recent good data.</li>
        <li><b>Rolls it out gradually</b> (1% → 10% → 50% → 100% of the data) and undoes it automatically if anything looks wrong.</li>
        <li><b>Remembers</b> the problem and the fix, and writes a short report.</li>
      </ol>
      <p>While a problem is being fixed, affected data is <b>held back</b> so wrong numbers never reach the reports. Once the
        fix is live, the held-back data is reprocessed automatically.</p>
      <p>If the agent is not sure, or the problem is one it has never been trained for, it <b>stops and asks you</b>.</p>
    </>,
  },
  {
    id: "screen", title: "Reading the screen",
    body: <>
      <p><b>Top bar.</b> The coloured status on the left is the single thing to watch:</p>
      <table className="t" style={{ marginBottom: 10 }}>
        <tbody>
          <tr><td><span className="pill ok">All systems healthy</span></td><td>Nothing to do.</td></tr>
          <tr><td><span className="pill bad">INC-0004 · agent …</span></td><td>The agent is fixing a problem. You can watch, but you do not need to act.</td></tr>
          <tr><td><span className="pill warn">INC-0004 needs your approval</span></td><td>Open it and decide (see <a href="#/manual/approve">Approving a fix</a>).</td></tr>
        </tbody>
      </table>
      <p><b>Pipeline time</b> is the time inside the data (each batch covers 15 minutes of trips). <b>Repair engine</b> shows
        whether fixes are written by Gemini AI or by the built-in offline playbook.</p>
      <p><b>Simple / Expert</b> switches how much detail you see. Simple is meant for day-to-day use. Expert shows every
        detector signal, safety check and chart. <b>Pause</b> stops new batches; the sun/moon button switches light and dark.</p>
      <p><b>Colours</b> mean the same everywhere: green healthy, amber warning or on hold, red failing, gold the agent at work.</p>
    </>,
  },
  {
    id: "daily", title: "Daily routine",
    body: <>
      <ol>
        <li>Open <a href="#/ops">Overview</a>. The banner at the top tells you, in one sentence, whether anything needs attention.</li>
        <li>Check <b>Rows on hold</b>. It should be 0. If it is not, an incident is in progress or waiting for you.</li>
        <li>Look at <b>Recent activity</b> for anything that happened since you last checked.</li>
        <li>If the top bar is amber, open the incident and make a decision.</li>
      </ol>
      <p>That's it: in normal operation the agent fixes catalogued problems on its own, and you only read the reports.</p>
    </>,
  },
  {
    id: "incident", title: "Following an incident",
    body: <>
      <p>Open <a href="#/incident">Incidents</a>. The list on the left shows every incident; the newest is selected. The row of seven
        steps shows how far the agent has got:</p>
      <table className="t">
        <tbody>
          <tr><td className="mono">DETE</td><td>Detect: the problem was noticed and given a type.</td></tr>
          <tr><td className="mono">DIAG</td><td>Diagnose: the likely cause, where it came from and what it affects.</td></tr>
          <tr><td className="mono">RETR</td><td>Retrieve: similar problems from memory.</td></tr>
          <tr><td className="mono">GENE</td><td>Generate: the code change.</td></tr>
          <tr><td className="mono">VALI</td><td>Validate: the safety test result and confidence.</td></tr>
          <tr><td className="mono">DEPL</td><td>Deploy: the gradual rollout.</td></tr>
          <tr><td className="mono">LEAR</td><td>Learn: stored in memory, report written.</td></tr>
        </tbody>
      </table>
      <p style={{ marginTop: 10 }}>The three boxes below summarise <b>what went wrong</b>, <b>what the agent did</b> and the
        <b> result</b>. <b>Show</b> next to “Code change” displays the exact lines changed (green = added, red = removed).
        <b> Report</b> opens the written incident report.</p>
    </>,
  },
  {
    id: "approve", title: "Approving or rejecting a fix",
    body: <>
      <p>The agent asks for a decision when:</p>
      <ul>
        <li>the problem does not match any type it knows (for example money suddenly arriving in cents),</li>
        <li>its fix did not pass the safety test with enough confidence, or</li>
        <li>a rollout showed a problem and was undone.</li>
      </ul>
      <p>Read the reason and the proposed fix, then click <b>Approve fix</b> or <b>Reject</b>.</p>
      <ul>
        <li><b>Approve</b>: the fix goes through the same gradual rollout, so it is still undone automatically if anything looks wrong.</li>
        <li><b>Reject</b>: nothing is changed, the data stays on hold, and the incident is handed to an engineer.</li>
      </ul>
      <p>If nobody decides within 15 minutes, the request expires and the incident is handed to an engineer.</p>
    </>,
  },
  {
    id: "test", title: "Trying it out with test faults",
    body: <>
      <ol>
        <li>Go to <a href="#/chaos">Test faults</a>.</li>
        <li>Press <b>Inject</b> on any card, e.g. <i>Column rename</i>.</li>
        <li>Open <a href="#/incident">Incidents</a> and watch the agent work (about 10 seconds).</li>
        <li>Go back and press <b>Clear</b> (or <b>Clear all faults</b>).</li>
      </ol>
      <p>Good ones to show: <i>Column rename</i> (crashes the pipeline), <i>Late-arriving data</i> (silently loses data),
        <i>Unannounced unit change</i> (the agent asks you) and the <i>Canary regression drill</i> together with any other
        fault (the rollout is undone automatically).</p>
    </>,
  },
  {
    id: "versions", title: "Code versions and learned fixes",
    body: <>
      <p><a href="#/deploy">Code versions</a> lists every version of the pipeline code. Select one to see what changed;
        <b> Make stable</b> switches back to it immediately. <b>Redeploy original v1</b> puts back the original code but keeps
        everything the agent has learned. Inject the same fault again and the agent will fix it straight from memory.</p>
      <p><a href="#/memory">Learned fixes</a> shows every problem the agent remembers and how it was fixed.</p>
    </>,
  },
  {
    id: "setup", title: "Setup and configuration",
    body: <>
      <p><b>Start:</b> run <span className="mono">.venv\Scripts\python run.py</span> in the project folder and open
        <span className="mono"> http://127.0.0.1:8000</span>. Add <span className="mono">--fresh</span> to start from a clean pipeline
        (learned fixes are kept). In VS Code use <i>Run and Debug → “SHPA: run console”</i>.</p>
      <p><b>Gemini AI:</b> copy <span className="mono">.env.example</span> to <span className="mono">.env</span>, set
        <span className="mono"> GEMINI_API_KEY</span>, and restart. Check the key with
        <span className="mono"> python -m shpa.check_llm</span>. Without a key the offline playbook is used, so everything still works.</p>
      <table className="t">
        <thead><tr><th>Setting (.env)</th><th>Default</th><th>Meaning</th></tr></thead>
        <tbody>
          <tr><td className="mono">GEMINI_MODEL</td><td className="mono">gemini-flash-latest</td><td>Which Gemini model to use</td></tr>
          <tr><td className="mono">SHPA_SOURCE</td><td className="mono">synthetic</td><td><span className="mono">tlc:data/tlc/&lt;file&gt;.parquet</span> replays real NYC TLC trips</td></tr>
          <tr><td className="mono">SHPA_GENERATOR</td><td className="mono">auto</td><td><span className="mono">playbook</span> forces offline mode</td></tr>
          <tr><td className="mono">SHPA_TICK_SECONDS</td><td className="mono">2.5</td><td>Seconds between batches</td></tr>
          <tr><td className="mono">SHPA_CONFIDENCE_THRESHOLD</td><td className="mono">0.85</td><td>Minimum safety-test confidence to deploy without asking</td></tr>
        </tbody>
      </table>
    </>,
  },
  {
    id: "trouble", title: "Troubleshooting",
    body: <>
      <table className="t">
        <tbody>
          <tr><td><b>“Connecting to the agent…” never goes away</b></td><td>The backend is not running. Start <span className="mono">run.py</span> and reload the page.</td></tr>
          <tr><td><b>Gemini stops working after a while</b></td><td>The free tier allows about 20 requests a day per model. The agent pauses Gemini and uses the playbook automatically; try again later or switch <span className="mono">GEMINI_MODEL</span>.</td></tr>
          <tr><td><b>Repair engine says “Offline playbook”</b></td><td>No Gemini key is set, or <span className="mono">SHPA_GENERATOR=playbook</span>. See Setup.</td></tr>
          <tr><td><b>An incident is stuck waiting</b></td><td>It needs your decision: open it and approve or reject.</td></tr>
          <tr><td><b>A fault keeps coming back</b></td><td>Test faults stay active until cleared. Go to Test faults → Clear all faults.</td></tr>
          <tr><td><b>I want to start over</b></td><td>Stop the server and start it with <span className="mono">--fresh</span>.</td></tr>
        </tbody>
      </table>
    </>,
  },
  {
    id: "glossary", title: "Glossary",
    body: <table className="t"><tbody>
      {[
        ["Batch", "One delivery of data (here: 15 minutes of trips)."],
        ["Data contract", "The rules the data must follow: required columns, no duplicates, valid values, sensible ranges."],
        ["On hold / quarantine", "Data kept out of the reports because it failed the contract. It is reprocessed after the fix."],
        ["Backfill", "Reprocessing held-back data once a fix is live."],
        ["Canary rollout", "Releasing a fix to a small share of the data first, then widening it step by step."],
        ["Rollback", "Undoing a fix automatically when the rollout shows a problem."],
        ["Escalation", "The agent stopping and asking a person to decide."],
        ["Confidence", "How strongly the safety test supports the fix (0–100%)."],
        ["Playbook", "Built-in repair templates used when Gemini is not configured."],
        ["Fix time (MTTR)", "Time from noticing a problem to the fix being live on all data."],
      ].map(([a, b]) => <tr key={a}><td style={{ width: 200 }}><b>{a}</b></td><td>{b}</td></tr>)}
    </tbody></table>,
  },
];

export function Manual({ args }: { state: Any; args: string[] }) {
  const sel = args[0];
  useEffect(() => {
    if (sel) document.getElementById(`m-${sel}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [sel]);
  return (
    <div className="page" style={{ maxWidth: 1180 }}>
      <div className="page-head">
        <div>
          <h1>User manual</h1>
          <p>Everything you need to use the console day to day.</p>
        </div>
      </div>
      <div className="grid" style={{ gridTemplateColumns: "220px minmax(0, 1fr)", alignItems: "start" }}>
        <div className="panel" style={{ position: "sticky", top: 0 }}>
          <div style={{ padding: "6px 0" }}>
            {SECTIONS.map((s, i) => (
              <a key={s.id} href={`#/manual/${s.id}`}
                onClick={() => document.getElementById(`m-${s.id}`)?.scrollIntoView({ behavior: "smooth", block: "start" })}
                style={{ display: "block", padding: "6px 14px", textDecoration: "none", fontSize: 12.5,
                         color: sel === s.id ? "var(--fg)" : "var(--fg-1)", background: sel === s.id ? "var(--sel)" : undefined }}>
                <span className="faint mono" style={{ marginRight: 8 }}>{String(i + 1).padStart(2, "0")}</span>{s.title}
              </a>
            ))}
          </div>
        </div>
        <div className="stack" style={{ gap: 12 }}>
          {SECTIONS.map((s, i) => (
            <section key={s.id} id={`m-${s.id}`} className="panel" style={{ scrollMarginTop: 12 }}>
              <header><span className="faint mono">{String(i + 1).padStart(2, "0")}</span><h3 style={{ fontSize: 13.5 }}>{s.title}</h3></header>
              <div className="body manual">{s.body}</div>
            </section>
          ))}
          <div className="faint" style={{ fontSize: 12 }}>Keyboard: <K>Ctrl</K> + <K>F</K> searches this page.</div>
        </div>
      </div>
    </div>
  );
}


