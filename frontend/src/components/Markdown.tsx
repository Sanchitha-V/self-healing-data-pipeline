import type { ReactNode } from "react";
import { Diff } from "./Diff";

function inline(s: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(\*\*[^*]+\*\*)|(`[^`]+`)|(_[^_]+_)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let k = 0;
  while ((m = re.exec(s))) {
    if (m.index > last) out.push(s.slice(last, m.index));
    const t = m[0];
    if (m[1]) out.push(<b key={k++}>{t.slice(2, -2)}</b>);
    else if (m[2]) out.push(<code key={k++}>{t.slice(1, -1)}</code>);
    else out.push(<i key={k++}>{t.slice(1, -1)}</i>);
    last = m.index + t.length;
  }
  if (last < s.length) out.push(s.slice(last));
  return out;
}

/** Minimal renderer for the agent's repair reports. */
export function Markdown({ text }: { text: string }) {
  const lines = text.split("\n");
  const out: ReactNode[] = [];
  let i = 0;
  let k = 0;
  while (i < lines.length) {
    const ln = lines[i];
    if (ln.startsWith("```")) {
      const lang = ln.slice(3).trim();
      const buf: string[] = [];
      i++;
      while (i < lines.length && !lines[i].startsWith("```")) buf.push(lines[i++]);
      i++;
      out.push(lang === "diff" ? <Diff key={k++} diff={buf.join("\n")} /> : <pre key={k++} className="code">{buf.join("\n")}</pre>);
      continue;
    }
    if (ln.startsWith("|")) {
      const rows: string[][] = [];
      while (i < lines.length && lines[i].startsWith("|")) {
        const cells = lines[i].split("|").slice(1, -1).map((c) => c.trim());
        if (!cells.every((c) => /^-*$/.test(c))) rows.push(cells);
        i++;
      }
      out.push(
        <table key={k++}><tbody>{rows.filter((r) => r.some(Boolean)).map((r, j) => (
          <tr key={j}>{r.map((c, x) => <td key={x} className={x === 0 ? "muted" : ""}>{inline(c)}</td>)}</tr>
        ))}</tbody></table>,
      );
      continue;
    }
    if (ln.startsWith("# ")) out.push(<h1 key={k++}>{inline(ln.slice(2))}</h1>);
    else if (ln.startsWith("## ")) out.push(<h2 key={k++}>{inline(ln.slice(3))}</h2>);
    else if (ln.startsWith("- [x] ") || ln.startsWith("- [ ] ")) {
      const ok = ln[3] === "x";
      out.push(<div key={k++} style={{ margin: "3px 0" }}><span className={ok ? "ok" : "bad"} style={{ fontFamily: "var(--mono)" }}>{ok ? "PASS" : "FAIL"}</span>{"  "}{inline(ln.slice(6))}</div>);
    } else if (ln.startsWith("- ")) out.push(<li key={k++}>{inline(ln.slice(2))}</li>);
    else if (ln.trim() === "---") out.push(<hr key={k++} style={{ border: 0, borderTop: "1px solid var(--line)", margin: "18px 0" }} />);
    else if (ln.trim()) out.push(<p key={k++}>{inline(ln.replace(/\s+$/, ""))}</p>);
    i++;
  }
  return <div className="md">{out}</div>;
}


