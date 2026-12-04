import { useState } from "react";
import { Code, Diff } from "../components/Diff";
import { IRefresh } from "../components/Icons";
import { fmtTime, human, post, tone, useFetch, type Any } from "../store";

export function Deployments({ state }: { state: Any }) {
  const data = useFetch<Any>("/api/versions", `${state.pipeline.stable_version}:${state.canary?.status}:${state.canary?.version}`);
  const [sel, setSel] = useState<number | null>(null);
  const [view, setView] = useState<"diff" | "source">("diff");
  const versions: Any[] = data?.versions ?? [];
  const cur = versions.find((v) => v.version === sel) ?? versions[0];

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Code versions</h1>
          <p>Every change the agent makes to the pipeline code (<span className="mono">stg_trips</span>) is kept here.
            You can compare versions and switch back to any earlier one.</p>
        </div>
        <span className="spacer" />
        <button className="btn" onClick={() => post("/api/control/reset-code")} title="Redeploy the original v1 code; incident memory is kept">
          <IRefresh size={13} />Redeploy original v1
        </button>
      </div>

      <div className="grid" style={{ gridTemplateColumns: "minmax(0, 0.9fr) minmax(0, 1.1fr)", alignItems: "start" }}>
        <div className="panel">
          <header><h3>Versions</h3><span className="spacer" /><span className="faint" style={{ fontSize: 12 }}>stable: <span className="mono">v{data?.stable}</span></span></header>
          <table className="t">
            <thead><tr><th>Ver</th><th>Status</th><th>Change</th><th>Author</th><th>Time</th></tr></thead>
            <tbody>{versions.map((v) => (
              <tr key={v.version} className={`click ${cur?.version === v.version ? "sel" : ""}`} onClick={() => setSel(v.version)}>
                <td className="mono" style={{ fontWeight: 500 }}>v{v.version}</td>
                <td><span className={`pill ${tone(v.status)}`}>{human(v.status)}</span></td>
                <td style={{ fontSize: 12.5 }}>{v.summary}{v.incident_id && <div className="faint mono" style={{ fontSize: 11 }}>{v.incident_id}</div>}</td>
                <td style={{ fontSize: 12 }}>{v.author}</td>
                <td className="mono faint" style={{ fontSize: 11.5 }}>{fmtTime(v.created_at)}</td>
              </tr>))}
            </tbody>
          </table>
        </div>

        <div className="panel">
          <header>
            <h3>{cur ? `v${cur.version}` : ""}</h3>
            {cur?.parent && <span className="muted" style={{ fontSize: 12 }}>parent v{cur.parent}</span>}
            <span className="spacer" />
            <div className="seg">
              <button className={view === "diff" ? "on" : ""} onClick={() => setView("diff")}>diff</button>
              <button className={view === "source" ? "on" : ""} onClick={() => setView("source")}>source</button>
            </div>
            {cur && cur.version !== data?.stable && cur.status !== "candidate" && (
              <button className="btn sm danger" onClick={() => post(`/api/versions/${cur.version}/rollback`)}>Make stable</button>
            )}
          </header>
          <div className="body">
            {cur ? (view === "diff" && cur.diff ? <Diff diff={cur.diff} maxHeight={560} /> : <Code source={cur.source} maxHeight={560} />) : <div className="empty">–</div>}
          </div>
        </div>
      </div>
    </div>
  );
}


