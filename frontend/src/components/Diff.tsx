import type { ReactNode } from "react";

const KW = new Set(["def", "return", "if", "else", "elif", "for", "in", "not", "and", "or", "import", "from", "as",
  "None", "True", "False", "lambda", "with", "try", "except", "raise", "is", "while", "class", "pass"]);

/** Tiny Python highlighter producing React nodes (no innerHTML). */
export function highlight(code: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(#.*$)|("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|(\b\d+(?:\.\d+)?\b)|([A-Za-z_][A-Za-z0-9_]*)(?=\s*\()|([A-Za-z_][A-Za-z0-9_]*)/gm;
  let last = 0;
  let m: RegExpExecArray | null;
  let k = 0;
  while ((m = re.exec(code))) {
    if (m.index > last) out.push(code.slice(last, m.index));
    const [tok] = m;
    if (m[1]) {
      const heal = /\[(auto-heal|candidate)[^\]]*\]/.exec(tok);
      out.push(<span key={k++} className={heal ? "tok-c tok-heal" : "tok-c"}>{tok}</span>);
    } else if (m[2]) out.push(<span key={k++} className="tok-s">{tok}</span>);
    else if (m[3]) out.push(<span key={k++} className="tok-n">{tok}</span>);
    else if (m[4]) out.push(<span key={k++} className={KW.has(tok) ? "tok-k" : "tok-f"}>{tok}</span>);
    else if (m[5] && KW.has(tok)) out.push(<span key={k++} className="tok-k">{tok}</span>);
    else out.push(tok);
    last = m.index + tok.length;
  }
  if (last < code.length) out.push(code.slice(last));
  return out;
}

export function Diff({ diff, maxHeight }: { diff: string; maxHeight?: number }) {
  if (!diff) return <div className="empty">No changes</div>;
  const lines = diff.split("\n");
  let a = 0;
  let b = 0;
  const rows: ReactNode[] = [];
  lines.forEach((ln, i) => {
    if (ln.startsWith("---") || ln.startsWith("+++")) return;
    const h = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)$/.exec(ln);
    if (h) {
      a = +h[1]; b = +h[2];
      rows.push(<div key={i} className="ln hunk"><span className="no" /><span className="no" /><span className="sg" /><span className="code">{ln}</span></div>);
      return;
    }
    if (ln === "" && i === lines.length - 1) return;
    const sign = ln[0];
    const body = ln.slice(1);
    if (sign === "+") {
      rows.push(<div key={i} className="ln add"><span className="no" /><span className="no">{b++}</span><span className="sg">+</span><span className="code">{highlight(body)}</span></div>);
    } else if (sign === "-") {
      rows.push(<div key={i} className="ln del"><span className="no">{a++}</span><span className="no" /><span className="sg">−</span><span className="code">{highlight(body)}</span></div>);
    } else {
      rows.push(<div key={i} className="ln"><span className="no">{a++}</span><span className="no">{b++}</span><span className="sg" /><span className="code">{highlight(body)}</span></div>);
    }
  });
  return <div className="diff" style={{ maxHeight }}>{rows}</div>;
}

export function Code({ source, maxHeight = 420 }: { source: string; maxHeight?: number }) {
  return (
    <div className="diff" style={{ maxHeight }}>
      {source.split("\n").map((l, i) => (
        <div key={i} className="ln" style={{ gridTemplateColumns: "38px 1fr" }}>
          <span className="no">{i + 1}</span><span className="code">{highlight(l)}</span>
        </div>
      ))}
    </div>
  );
}


