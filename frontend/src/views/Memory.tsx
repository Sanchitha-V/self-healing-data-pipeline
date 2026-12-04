import { useState } from "react";
import { Meter } from "../components/Charts";
import { Diff } from "../components/Diff";
import { ISearch } from "../components/Icons";
import { fmtDur, fmtTime, tone, human, useFetch, useMode, type Any } from "../store";

export function Memory({ state }: { state: Any }) {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const data = useFetch<Any>(`/api/memory${query ? `?q=${encodeURIComponent(query)}` : ""}`, state.kpis.memory);
  const [sel, setSel] = useState<number | null>(null);
  const items: Any[] = data?.items ?? [];
  const cur = items.find((m) => m.id === sel) ?? items[0];
  const mode = useMode();

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Learned fixes</h1>
          <p>Every problem the agent handles is remembered together with its fix. When a similar problem appears, the agent
            looks here first, and an exact repeat is fixed straight from memory.
            <span className="faint"> Search: {state.retrieval}.</span></p>
        </div>
      </div>

      {mode === "expert" && <div className="panel" style={{ marginBottom: 12 }}>
        <header><h3>Probe retrieval</h3><span className="muted" style={{ fontSize: 12 }}>type a signature, e.g. <span className="mono">class_schema_rename missing_fare_amount exc_KeyError</span></span></header>
        <div className="body">
          <form className="row" onSubmit={(e) => { e.preventDefault(); setQuery(q.trim()); }}>
            <input className="in mono" style={{ flex: 1 }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="fault signature tokens…" />
            <button className="btn primary"><ISearch size={13} />Search</button>
          </form>
          {data?.hits?.length > 0 && (
            <table className="t" style={{ marginTop: 10 }}>
              <thead><tr><th>Incident</th><th>Class</th><th>Fix</th><th className="r">Similarity</th></tr></thead>
              <tbody>{data.hits.map((h: Any) => (
                <tr key={h.memory_id} className="click" onClick={() => setSel(h.memory_id)}>
                  <td className="mono">{h.incident_id}</td><td className="mono" style={{ fontSize: 12 }}>{h.fault_class}</td>
                  <td>{h.patch_summary}</td>
                  <td className="r" style={{ width: 140 }}><div className="mono" style={{ fontSize: 12 }}>{h.similarity.toFixed(3)}</div><Meter value={h.similarity} tone="var(--accent)" /></td>
                </tr>))}
              </tbody>
            </table>
          )}
          {query && data && !data.hits?.length && <div className="faint" style={{ marginTop: 10 }}>No matches.</div>}
        </div>
      </div>}

      <div className="grid" style={{ gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1fr)", alignItems: "start" }}>
        <div className="panel">
          <header><h3>Stored incident-fix pairs</h3><span className="spacer" /><span className="faint mono" style={{ fontSize: 11 }}>{items.length}</span></header>
          {items.length ? (
            <table className="t">
              <thead><tr><th>#</th><th>Incident</th><th>Class</th><th>Outcome</th><th>Source</th><th className="r">MTTR</th></tr></thead>
              <tbody>{items.map((m) => (
                <tr key={m.id} className={`click ${cur?.id === m.id ? "sel" : ""}`} onClick={() => setSel(m.id)}>
                  <td className="mono faint">{m.id}</td>
                  <td className="mono">{m.incident_id}<div className="faint" style={{ fontSize: 11 }}>{fmtTime(m.created_at)}</div></td>
                  <td className="mono" style={{ fontSize: 12 }}>{m.fault_class}</td>
                  <td><span className={`pill ${tone(m.outcome)}`}>{human(m.outcome)}</span></td>
                  <td>{m.generator}</td>
                  <td className="r mono">{fmtDur(m.mttr_s)}</td>
                </tr>))}
              </tbody>
            </table>
          ) : <div className="empty">Memory is empty. Resolve an incident to store the first pair.</div>}
        </div>

        <div className="panel">
          <header><h3>{cur ? `${cur.incident_id} · ${cur.patch_summary}` : "Details"}</h3></header>
          {cur ? (
            <div className="body stack" style={{ gap: 12 }}>
              <div className="kv">
                <span>Diagnosis</span><span>{cur.diagnosis}</span>
                {mode === "expert" && <><span>Signature</span><span className="chips">{cur.signature.split(" ").slice(0, 24).map((t: string, i: number) => <span key={i} className="chip">{t}</span>)}</span></>}
              </div>
              <Diff diff={cur.diff} maxHeight={420} />
            </div>
          ) : <div className="empty">–</div>}
        </div>
      </div>
    </div>
  );
}


