import type { SVGProps } from "react";

type P = SVGProps<SVGSVGElement> & { size?: number };
const base = (size = 16): SVGProps<SVGSVGElement> => ({
  width: size, height: size, viewBox: "0 0 16 16", fill: "none", stroke: "currentColor",
  strokeWidth: 1.4, strokeLinecap: "square", strokeLinejoin: "miter",
});

export const Mark = ({ size = 22 }: P) => (
  <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden>
    <rect width="32" height="32" rx="3" fill="var(--bg-3)" />
    <path d="M8 20a8 8 0 1 1 8 4" fill="none" stroke="var(--accent)" strokeWidth="2.6" strokeLinecap="square" />
    <path d="M13.5 21l3.2 3-3.2 3" fill="none" stroke="var(--accent)" strokeWidth="2.6" />
    <circle cx="16" cy="16" r="2.4" fill="var(--fg)" />
  </svg>
);
export const IOps = (p: P) => (<svg {...base(p.size)} {...p}><path d="M1 8h3l2-5 4 10 2-5h3" /></svg>);
export const IIncident = (p: P) => (<svg {...base(p.size)} {...p}><path d="M8 1.5 15 14H1z" /><path d="M8 6v3.5M8 11.2v.6" /></svg>);
export const IChaos = (p: P) => (<svg {...base(p.size)} {...p}><path d="M9 1 3 9h5l-1 6 6-8H8z" /></svg>);
export const IMemory = (p: P) => (<svg {...base(p.size)} {...p}><ellipse cx="8" cy="3.5" rx="5.5" ry="2" /><path d="M2.5 3.5v9c0 1.1 2.5 2 5.5 2s5.5-.9 5.5-2v-9M2.5 8c0 1.1 2.5 2 5.5 2s5.5-.9 5.5-2" /></svg>);
export const IDeploy = (p: P) => (<svg {...base(p.size)} {...p}><circle cx="4" cy="3.5" r="1.6" /><circle cx="4" cy="12.5" r="1.6" /><circle cx="12" cy="6" r="1.6" /><path d="M4 5.1v5.8M12 7.6c0 2.4-3 2.6-6.6 4" /></svg>);
export const IEval = (p: P) => (<svg {...base(p.size)} {...p}><path d="M2 14h12M4 14V8M8 14V3M12 14v-4" /></svg>);
export const IArch = (p: P) => (<svg {...base(p.size)} {...p}><path d="m8 1.5 6.5 3.2L8 8 1.5 4.7z" /><path d="m1.5 8 6.5 3.3L14.5 8M1.5 11.3 8 14.5l6.5-3.2" /></svg>);
export const IPlay = (p: P) => (<svg {...base(p.size)} {...p}><path d="M4 2.5v11L13 8z" /></svg>);
export const IPause = (p: P) => (<svg {...base(p.size)} {...p}><path d="M5 3v10M11 3v10" /></svg>);
export const ISun = (p: P) => (<svg {...base(p.size)} {...p}><circle cx="8" cy="8" r="3" /><path d="M8 1v1.8M8 13.2V15M1 8h1.8M13.2 8H15M3 3l1.3 1.3M11.7 11.7 13 13M3 13l1.3-1.3M11.7 4.3 13 3" /></svg>);
export const IMoon = (p: P) => (<svg {...base(p.size)} {...p}><path d="M13.5 9.5A6 6 0 0 1 6.5 2.5a6 6 0 1 0 7 7z" /></svg>);
export const ICheck = (p: P) => (<svg {...base(p.size)} {...p}><path d="m3 8.5 3 3 7-7" /></svg>);
export const IX = (p: P) => (<svg {...base(p.size)} {...p}><path d="m4 4 8 8M12 4l-8 8" /></svg>);
export const IArrow = (p: P) => (<svg {...base(p.size)} {...p}><path d="M2 8h11M9 4l4 4-4 4" /></svg>);
export const IRefresh = (p: P) => (<svg {...base(p.size)} {...p}><path d="M13.5 8A5.5 5.5 0 1 1 11.6 3.8" /><path d="M13 1.5v3h-3" /></svg>);
export const IDoc = (p: P) => (<svg {...base(p.size)} {...p}><path d="M3.5 1.5h6l3 3v10h-9z" /><path d="M9.5 1.5v3h3M5.5 8h5M5.5 10.5h5" /></svg>);
export const IBook = (p: P) => (<svg {...base(p.size)} {...p}><path d="M2 2.5h4.5A1.5 1.5 0 0 1 8 4v10a1.5 1.5 0 0 0-1.5-1.5H2zM14 2.5H9.5A1.5 1.5 0 0 0 8 4v10a1.5 1.5 0 0 1 1.5-1.5H14z" /></svg>);
export const ISearch =(p: P) => (<svg {...base(p.size)} {...p}><circle cx="7" cy="7" r="4.5" /><path d="m10.5 10.5 4 4" /></svg>);

export function StepIcon({ status }: { status: string }) {
  if (status === "done") return <ICheck className="ico-st ok" />;
  if (status === "failed") return <IX className="ico-st bad" />;
  if (status === "blocked") return <IIncident className="ico-st warn" />;
  if (status === "running")
    return (
      <svg className="ico-st accent" viewBox="0 0 16 16">
        <circle cx="8" cy="8" r="5.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeDasharray="20 20">
          <animateTransform attributeName="transform" type="rotate" from="0 8 8" to="360 8 8" dur="0.9s" repeatCount="indefinite" />
        </circle>
      </svg>
    );
  return (
    <svg className="ico-st faint" viewBox="0 0 16 16"><circle cx="8" cy="8" r="5" fill="none" stroke="currentColor" strokeWidth="1.4" /></svg>
  );
}


