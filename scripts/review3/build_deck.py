"""Build the Review-3 deck strictly in the template's own style (Times New Roman, template placeholders/tables).

    python scripts/review3/build_deck.py <out.pptx> <capture dir with runs.json + screenshots>

Needs python-pptx + Pillow (a separate docs environment is fine). Numbers are read from:
    data/bench/results.json          offline benchmark (all five systems)
    data/bench/results_gemini.json   Gemini benchmark (B3 + full agent), merged by merge_gemini.py
    shpa/models/classifier_eval.json learned-classifier evaluation
    <capture dir>/runs.json          live scripted run behind the screenshots
"""
import copy
import json
import sys
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.text.text import _Paragraph
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(sys.argv[1])
CAP = Path(sys.argv[2])
TEMPLATE = Path(__file__).with_name("template.pptx")
BENCH = json.loads((ROOT / "data" / "bench" / "results.json").read_text())
GEM = json.loads((ROOT / "data" / "bench" / "results_gemini.json").read_text())
CLF = json.loads((ROOT / "shpa" / "models" / "classifier_eval.json").read_text())
REAL = json.loads((ROOT / "data" / "bench" / "results_real.json").read_text())
CLFR = json.loads((ROOT / "shpa" / "models" / "classifier_eval_real.json").read_text())
RUNS = json.loads((CAP / "runs.json").read_text())
DATE = "28-10-2026"
FONT = "Times New Roman"
BLACK = RGBColor(0, 0, 0)
I = Inches

prs = Presentation(str(TEMPLATE))


# ------------------------------------------------------------------ structure: continuation slides
def duplicate(index: int):
    """Copy slide `index` (shapes only, pictures skipped) and place the copy right after it."""
    src = prs.slides[index]
    new = prs.slides.add_slide(src.slide_layout)
    for shp in list(new.shapes):
        shp._element.getparent().remove(shp._element)
    for shp in src.shapes:
        if shp.shape_type == 13:
            continue
        new.shapes._spTree.append(copy.deepcopy(shp._element))
    lst = prs.slides._sldIdLst
    el = lst[-1]
    lst.remove(el)
    lst.insert(index + 1, el)


# template: 0 title, 1 approval, 2 aim, 3 abstract, 4 lit, 5 gap, 6 objectives, 7 framework, 8 FR, 9 modules,
# 10 results, 11 conclusion, 12 outcome, 13 refs  ->  add lit (contd.), 3 x results (contd.), refs (contd.)
duplicate(13)
for _ in range(4):
    duplicate(10)
duplicate(4)
S = list(prs.slides)   # 0 title 1 approval 2 aim 3 abstract 4-5 lit 6 gap 7 obj 8 arch 9 FR 10 modules
                       # 11-15 results 16 conclusion 17 outcome 18-19 refs


# ------------------------------------------------------------------ helpers
def run(p, t, size, bold=False, italic=False, color=None):
    r = p.add_run()
    r.text = t
    f = r.font
    f.name = FONT
    f.size = Pt(size)
    f.bold = bold
    f.italic = italic
    if color is not None:
        f.color.rgb = color
    rPr = r._r.get_or_add_rPr()
    etree.SubElement(rPr, qn("a:cs")).set("typeface", FONT)
    return r


def fill(tf, paras, size=18):
    """item = str | (str, level) | [(text, bold), ...] | ([(text, bold), ...], level)."""
    tf.clear()
    tf.auto_size = MSO_AUTO_SIZE.NONE
    for n, item in enumerate(paras):
        level = 0
        if isinstance(item, tuple) and len(item) == 2 and isinstance(item[1], int):
            item, level = item
        p = tf.paragraphs[0] if n == 0 else tf.add_paragraph()
        p.level = level
        for t, b in ([(item, False)] if isinstance(item, str) else item):
            run(p, t, size - 2 * level, bold=b)
        p.space_after = Pt(4)


def body(slide):
    return next(sh for sh in slide.shapes if sh.is_placeholder and sh.placeholder_format.idx == 1)


def set_title(slide, text):
    rs = slide.shapes.title.text_frame.paragraphs[0].runs
    rs[0].text = text
    for extra in rs[1:]:
        extra._r.getparent().remove(extra._r)


def remove(sh):
    sh._element.getparent().remove(sh._element)


def set_bu_none(p):
    pPr = p._p.get_or_add_pPr()
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum", "a:buBlip"):
        for el in pPr.findall(qn(tag)):
            pPr.remove(el)
    bu = etree.Element(qn("a:buNone"))
    nxt = next((c for c in pPr if c.tag in (qn("a:tabLst"), qn("a:defRPr"), qn("a:extLst"))), None)
    (nxt.addprevious(bu) if nxt is not None else pPr.append(bu))


def textbox(slide, x, y, w, h, paras, size=14, align=PP_ALIGN.LEFT):
    tb = slide.shapes.add_textbox(I(x), I(y), I(w), I(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.clear()
    for n, item in enumerate(paras):
        p = tf.paragraphs[0] if n == 0 else tf.add_paragraph()
        p.alignment = align
        for t, b in ([(item, False)] if isinstance(item, str) else item):
            run(p, t, size, bold=b)
    return tb


def table(slide, x, y, w, rows, col_w, size=12, row_h=0.32, align_right=()):
    """Plain table in the template's default table style."""
    nr, nc = len(rows), len(rows[0])
    gf = slide.shapes.add_table(nr, nc, I(x), I(y), I(w), I(row_h * nr))
    tbl = gf.table
    tot = sum(col_w)
    for j, cw in enumerate(col_w):
        tbl.columns[j].width = I(w * cw / tot)
    for i in range(nr):
        tbl.rows[i].height = I(row_h)
        for j in range(nc):
            cell = tbl.cell(i, j)
            cell.margin_left = cell.margin_right = I(0.06)
            cell.margin_top = cell.margin_bottom = I(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = cell.text_frame
            tf.word_wrap = True
            val, bold = rows[i][j], i == 0
            if isinstance(val, tuple):
                val, bold = val
            for n, part in enumerate(str(val).split("\n")):
                p = tf.paragraphs[0] if n == 0 else tf.add_paragraph()
                if j in align_right:
                    p.alignment = PP_ALIGN.RIGHT
                run(p, part, size, bold=bold)
    return gf


def rect(slide, x, y, w, h, lines, size=12):
    s = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, I(x), I(y), I(w), I(h))
    s.fill.solid()
    s.fill.fore_color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    s.line.color.rgb = BLACK
    s.line.width = Pt(1)
    s.shadow.inherit = False
    tf = s.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = I(0.04)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.clear()
    for n, line in enumerate(lines):
        p = tf.paragraphs[0] if n == 0 else tf.add_paragraph()
        p.alignment = PP_ALIGN.CENTER
        run(p, line, size if n == 0 else size - 2, bold=(n == 0 and len(lines) > 1), color=BLACK)
    return s


def arrow(slide, x1, y1, x2, y2, head=True):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, I(x1), I(y1), I(x2), I(y2))
    c.line.color.rgb = BLACK
    c.line.width = Pt(1)
    if head:
        etree.SubElement(c.line._get_or_add_ln(), qn("a:tailEnd")).set("type", "triangle")
    return c


for sl in S:
    for sh in sl.shapes:
        if sh.is_placeholder and "DATE" in str(sh.placeholder_format.type):
            sh.text_frame.text = DATE

# numbers used in the text
sm = BENCH["summary"]
ours = sm["OURS"]
gsum = GEM["summary"]
k = RUNS["kpis"]
n_live = len(RUNS["rows"])


def pct(v, d=1):
    return "n/a" if v is None else f"{v:.{d}f}"


# ------------------------------------------------------------------ 1. title (edit template text in place)
s = S[0]
paras = s.shapes.title.text_frame.paragraphs
for p in paras:
    for r in p.runs:
        hl = r._r.find(qn("a:rPr") + "/" + qn("a:highlight"))
        if hl is not None:
            hl.getparent().remove(hl)
runs = [r for p in paras for r in p.runs]
big = [r for r in runs if r.font.size is not None and r.font.size.pt >= 30]
small = [r for r in runs if r not in big]
small[0].text = "B.Tech  BCSE497J – Project - I"
for r in small[1:]:
    r.text = ""
big[0].text = "Self-Healing Data Pipeline Agent"
for r in big[1:]:
    r.text = ""
team = next(sh for sh in s.shapes if sh.name == "object 3")
names = [p for p in team.text_frame.paragraphs if "Name" in "".join(r.text for r in p.runs)]
tp = names[0]._p
for p in names[1:]:
    p._p.getparent().remove(p._p)
members = [("Sanchitha V", "23BCB0077"), ("Harshit Arora", "23BDS0002"), ("Shyam Agarwal", "23BCI0250")]
els, anchor = [tp], tp
for _ in members[1:]:
    cp = copy.deepcopy(tp)
    anchor.addnext(cp)
    anchor = cp
    els.append(cp)
for el, (n, reg) in zip(els, members):
    p = _Paragraph(el, team.text_frame)
    p.runs[0].text = f"{n}\t({reg})"
    for r in p.runs[1:]:
        r.text = ""
    pPr = p._p.get_or_add_pPr()
    for old in pPr.findall(qn("a:tabLst")):
        pPr.remove(old)
    tabs = etree.Element(qn("a:tabLst"))
    t = etree.SubElement(tabs, qn("a:tab"))
    t.set("pos", str(int(I(3.0))))
    t.set("algn", "l")
    nxt = next((c for c in pPr if c.tag in (qn("a:defRPr"), qn("a:extLst"))), None)
    (nxt.addprevious(tabs) if nxt is not None else pPr.append(tabs))
for p in team.text_frame.paragraphs:
    if "Guide" in "".join(r.text for r in p.runs) and "<<" in "".join(r.text for r in p.runs):
        p.runs[0].text = "Dr. Nalini N"
        for r in p.runs[1:]:
            r.text = ""

# ------------------------------------------------------------------ 3. aim
fill(body(S[2]).text_frame, [
    [("To ", False), ("design, develop and evaluate an autonomous agentic AI system that continuously monitors data pipelines, "
                      "detects failures and anomalies, diagnoses root causes, generates repair code, validates it through "
                      "shadow testing and deploys it under a staged rollout with automatic rollback.", False)],
    [("Secondary aims:", True)],
    ("Close the loop between detection and remediation, which existing monitoring and validation tools leave open.", 1),
    ("Reduce Mean Time to Repair for a defined fault catalogue, measured against rule-based, anomaly-only and LLM-only baselines.", 1),
    ("Preserve institutional knowledge in a retrievable (RAG) memory of incident-fix pairs.", 1),
    ("Keep a human in control of any fault outside the agent's catalogue or confidence threshold.", 1),
    ("Provide a reproducible fault-injection benchmark for evaluating self-healing behaviour.", 1),
], size=20)

# ------------------------------------------------------------------ 4. abstract
fill(body(S[3]).text_frame, [
    [("Context: ", True), ("data pipelines feed analytics and ML; failures from schema drift, data-quality violations, upstream "
                           "contract changes and late data are routine, and their repair is almost entirely manual.", False)],
    [("Problem: ", True), ("monitoring tools (Datadog, Prometheus) and validators (Great Expectations, TFDV, Deequ) only detect "
                           "and alert; LLM systems such as RCACopilot only diagnose. None closes the loop to a validated, "
                           "deployed fix.", False)],
    [("Proposed solution: ", True), ("an agent running Detect → Diagnose → Retrieve → Generate → Validate → Deploy → Learn as a "
                                     "LangGraph state machine: LLM (Gemini) repair with RAG over past incidents, sandboxed "
                                     "shadow validation, and a canary rollout with automatic rollback.", False)],
    [("Progress at Review 3: ", True), (f"a working prototype, evaluated on synthetic and real NYC TLC trip data. On a 7-fault "
                                        f"benchmark it fixed {pct(ours['fix_success'], 0)}% of catalogued faults with "
                                        f"{pct(ours['false_deploy'], 0)}% false deployments and escalated the unknown fault "
                                        f"every time; a learned classifier and dense RAG memory are integrated.", False)],
], size=18)

# ------------------------------------------------------------------ 5/6. literature
LIT = [
    ["[1] AIOpsLab (Chen et al., MLSys 2025)", "Benchmark for autonomous AIOps agents across the incident lifecycle.",
     "Live microservices, fault injection, telemetry; scores detect, localise, diagnose, mitigate.",
     "+ Reproducible, open.\n− Infrastructure faults only; no data-layer faults.",
     "Agents detect well but degrade on multi-step mitigation; we adopt its fault-injection method."],
    ["[2] Building AI Agents for Autonomous Clouds (Shetty et al., SoCC 2024)",
     "Design principles for deployable autonomous operations agents.",
     "Position paper from production incident-management practice.", "+ Clear safety guidance.\n− No implementation or evaluation.",
     "Autonomy needs an action interface and an explicit safety envelope."],
    ["[3] RCACopilot (Chen et al., EuroSys 2024)", "LLM-based root-cause analysis of cloud incidents.",
     "Alert-type handlers gather diagnostics; LLM predicts root-cause category. One year of Microsoft incidents.",
     "+ Real production data.\n− Stops at diagnosis; no fix.", "RCA accuracy up to 0.766; the remediation half of the loop remains open."],
    ["[4] Root-Cause and Mitigation with LLMs (Ahmed et al., ICSE 2023)", "Recommend root cause and mitigation from incident text.",
     "Fine-tuned GPT-3.x; BLEU / ROUGE plus expert review.", "+ Rigorous evaluation.\n− Advice only, never executable code.",
     "Lexical metrics diverge from experts; we score fixes by execution instead."],
    ["[5] Data Validation for ML – TFDV (Breck et al., SysML 2019)", "Catch data errors before they reach models.",
     "Infer a schema from history; validate each batch; flag skew.", "+ Proven at Google scale.\n− Detection only; no repair.",
     "Schema validation catches most data errors; basis of our data contract."],
    ["[6] Deequ (Schelter et al., PVLDB 2018)", "Declarative unit tests for data at scale.",
     "Constraint API, incremental metrics, anomaly detection on metric history.",
     "+ Scales to Amazon data.\n− Rules are human-written and static.", "Maintenance stays with engineers; our agent adapts the code instead."],
    ["[7] APR with Large LMs (Xia et al., ICSE 2023)", "Does LLM patching beat classical program repair?",
     "LLMs on standard APR benchmarks under matched budgets.", "+ LLM repair is strongest.\n− Needs a test suite as oracle.",
     "Pipelines have no test suite, which motivates our differential shadow test."],
    ["[8] SWE-bench (Jimenez et al., ICLR 2024)", "Measure LLMs on real repository-scale repair.",
     "2,294 GitHub issue–patch pairs with execution-based checks.", "+ Realistic benchmark.\n− General software, not data faults.",
     "Unassisted LLM repair is far from solved; justifies retrieval + validation scaffolding."],
]
for n, idx in enumerate((4, 5)):
    s = S[idx]
    set_title(s, "Literature Review" if n == 0 else "Literature Review (contd.)")
    for sh in list(s.shapes):
        if sh.shape_type == 13 or (sh.is_placeholder and sh.placeholder_format.idx == 1):
            remove(sh)
    gf = table(s, 0.5, 1.5, 12.33, [["Paper", "Objective", "Methodology", "Pros/Cons", "Findings"]] + LIT[n * 4:(n + 1) * 4],
               [2.6, 2.3, 2.6, 2.3, 2.5], size=12, row_h=0.42)
    for i in range(1, 5):
        gf.table.rows[i].height = I(1.18)
        for r in gf.table.cell(i, 0).text_frame.paragraphs[0].runs:
            r.font.bold = True

# ------------------------------------------------------------------ 7. research gap
fill(body(S[6]).text_frame, [
    [("1. Detection and remediation remain separate: ", True), ("TFDV and Deequ detect; RCACopilot diagnoses (0.766).", False)],
    ("Prototype: closed loop from detection to a deployed, validated fix (addressed).", 1),
    [("2. Agentic operations target infrastructure, not data: ", True), ("AIOpsLab has no data-layer faults.", False)],
    ("Prototype: 7-fault data-layer catalogue with exact ground truth, evaluated on synthetic and real TLC data (addressed).", 1),
    [("3. No repair oracle for pipelines: ", True), ("program repair assumes a test suite; pipelines have none.", False)],
    ("Prototype: differential test against the stable version on known-good history (addressed).", 1),
    [("4. Incident memory is not reused: ", True), ("Reflexion shows episodic memory helps agents.", False)],
    ("Prototype: RAG memory (Gemini embeddings + FAISS) feeding the repair LLM; exact repeats reused (addressed).", 1),
    [("5. No unified remediation layer across Airflow, dbt and Great Expectations.", True)],
    ("Prototype: common runner and contract interface; tool adapters planned for the next reviews.", 1),
], size=18)

# ------------------------------------------------------------------ 8. objectives (template SDG/TRL row kept)
s = S[7]
b = body(s)
b.left, b.top, b.width, b.height = I(0.92), I(1.55), I(11.5), I(3.2)
fill(b.text_frame, [
    [("Ingestion & monitoring", True), (" – synthetic feed or NYC TLC file replay, telemetry for every batch (implemented).", False)],
    [("Drift & anomaly detection", True), (" – contract, z-scores, KS, IsolationForest; rules + learned classifier (implemented).", False)],
    [("Root-cause diagnosis", True), (" – evidence bundle with lineage and an LLM hypothesis (implemented).", False)],
    [("Repair code generation", True), (" – Gemini patches with RAG context; offline playbook (implemented, LLM eval partial).", False)],
    [("Shadow validation", True), (" – sandboxed run and differential test, confidence gate 0.85 (implemented).", False)],
    [("Staged deployment & learning", True), (" – canary 1→100% with rollback; RAG incident memory (implemented).", False)],
], size=15)
textbox(s, 0.5, 5.35, 1.7, 1.5, [[("SDG 9", True)], "Industry, Innovation & Infrastructure", [("SDG 8, SDG 12", True)]], size=11)
textbox(s, 8.65, 5.75, 4.3, 1.1, [[("TRL: ", True), ("4 – validated in lab (now); target 5", False)],
                                  [("Outcome: ", True), ("conference paper (Scopus) – manuscript in preparation", False)]], size=12)

# ------------------------------------------------------------------ 9. framework / architecture
s = S[8]
remove(body(s))
textbox(s, 0.5, 1.45, 8, 0.3, [[("Monitored pipeline", True)]], size=12)
pipe = [("trips_feed", "synthetic / NYC TLC"), ("ingest", "raw archive"), ("contract check", "upstream schema"),
        ("stg_trips", "versioned model"), ("staging suite", "11 expectations"), ("fct_trips", "warehouse"),
        ("zone mart", "revenue by zone"), ("ops_dashboard", "consumers")]
pw, pg, px, py = 1.38, 0.17, 0.55, 1.78
for i, (n, d) in enumerate(pipe):
    x = px + i * (pw + pg)
    rect(s, x, py, pw, 0.62, [n, d], size=11)
    if i < len(pipe) - 1:
        arrow(s, x + pw, py + 0.31, x + pw + pg, py + 0.31)
rect(s, 0.55, 2.68, 5.4, 0.4, ["Telemetry & event bus (metrics, schemas, errors)"], size=11)
arrow(s, 1.24, py + 0.62, 1.24, 2.68)
arrow(s, 5.55, py + 0.62, 5.55, 2.68)
textbox(s, 1.55, 3.15, 4, 0.3, [[("Agent loop (LangGraph)", True)]], size=12)
loop = [("1. Detect", "rules + learned", "classifier"), ("2. Diagnose", "evidence, lineage,", "LLM hypothesis"),
        ("3. Retrieve", "RAG: embeddings", "+ FAISS"), ("4. Generate", "Gemini patch /", "playbook / reuse"),
        ("5. Validate", "sandbox, differential", "test, conf ≥ 0.85"), ("6. Deploy", "canary 1→10→50→100%", "auto-rollback"),
        ("7. Learn", "memory, versions,", "report")]
lw, lg, lx, ly = 1.62, 0.15, 0.55, 3.5
for i, (n, a, c) in enumerate(loop):
    x = lx + i * (lw + lg)
    rect(s, x, ly, lw, 1.0, [n, a, c], size=12)
    if i < len(loop) - 1:
        arrow(s, x + lw, ly + 0.5, x + lw + lg, ly + 0.5)
arrow(s, 1.36, 3.08, 1.36, ly)
vx = lx + 4 * (lw + lg) + lw / 2
dx = lx + 5 * (lw + lg) + lw / 2
l7 = lx + 6 * (lw + lg) + lw / 2
rect(s, vx - 1.6, 4.95, 3.2, 0.8, ["Human escalation", "unknown / low confidence / rollback / disagreement"], size=12)
arrow(s, vx, ly + 1.0, vx, 4.95)
rect(s, 10.25, 4.95, 2.53, 0.8, ["Incident memory", "incident-fix pairs, vectors"], size=12)
arrow(s, l7, ly + 1.0, l7, 4.95)
sx = px + 3 * (pw + pg) + pw * 0.8
for a, b_, c_, d_, h in [(dx, ly, dx, 3.3, False), (dx, 3.3, sx, 3.3, False), (sx, 3.3, sx, py + 0.62, True)]:
    arrow(s, a, b_, c_, d_, head=h)
textbox(s, sx + 0.1, 2.72, 4.5, 0.3, ["patched stg_trips, released through the canary"], size=11)
textbox(s, 0.5, 6.0, 12.3, 0.6, [[("Safety envelope: ", True),
                                  ("static policy check, isolated sandbox, confidence gate, canary health gate, automatic rollback, "
                                   "quarantine of failing partitions, human approval outside the catalogue.", False)]], size=13)

# ------------------------------------------------------------------ 10. functional requirements
s = S[9]
remove(body(s))
frs = [("FR-1", "Ingest logs, schemas and quality metrics from every pipeline run.", "No run missing from the store.",
        "Met (synthetic + real TLC replay); Airflow pending"),
       ("FR-2", "Detect drift and quality violations; classify into the fault catalogue.", "Correct class for injected faults.",
        f"Met – {pct(CLF['combined']['accuracy'] * 100)}% on 280 test batches"),
       ("FR-3", "Produce a root-cause hypothesis with supporting evidence.", "Cause matches injected fault.", "Met"),
       ("FR-4", "Retrieve similar past incidents and fixes as context.", "Retrieved incidents share the class.",
        "Met (dense RAG: embeddings + FAISS)"),
       ("FR-5", "Generate an executable repair patch in Python or SQL.", "Patch runs on the shadow dataset.", "Partly met (Python only)"),
       ("FR-6", "Shadow-validate every candidate before deployment.", "No deployment without a shadow run.", "Met"),
       ("FR-7", "Deploy progressively; roll back automatically on regression.", "Rollback within one interval.", "Met – drill rolled back at 1%"),
       ("FR-8", "Escalate when unclassified or below confidence threshold.", "No autonomous deploy below threshold.", "Met – 100% escalated"),
       ("FR-9", "Record every incident and emit a repair report.", "Record + report per incident.", "Met")]
table(s, 0.6, 1.55, 12.1, [["ID", "Requirement", "Acceptance criterion", "Status (Review 3)"]] + [list(f) for f in frs],
      [0.8, 5.0, 3.1, 3.2], size=13, row_h=0.5)

# ------------------------------------------------------------------ 11. modules
s = S[10]
remove(body(s))
mods = [("M1 Ingestion & Telemetry", "Synthetic feed + NYC TLC replay, event bus, SQLite run store, raw lake", "Sanchitha V", "Implemented"),
        ("M2 Detection & Classification", "Contract, z-scores, KS, IsolationForest; rules + gradient-boosted classifier", "Sanchitha V", "Implemented"),
        ("M3 Diagnosis & Retrieval", "Evidence bundle, lineage, Gemini; RAG memory (Gemini embeddings + FAISS)", "Harshit Arora", "Implemented"),
        ("M4 Repair Generation", "Gemini (google-genai) with RAG examples, quota-aware playbook fallback", "Harshit Arora", "Implemented (eval partial)"),
        ("M5 Shadow Validation", "AST policy, isolated subprocess sandbox, differential test", "Shyam Agarwal", "Implemented"),
        ("M6 Deployment, Memory & Dashboard", "Canary + rollback, DuckDB, FastAPI + React console", "Shyam Agarwal", "Implemented")]
table(s, 0.6, 1.55, 12.1, [["Module", "Core technologies (as implemented)", "Owner", "Status"]] + [list(m) for m in mods],
      [3.1, 5.4, 1.7, 2.3], size=13, row_h=0.6)
textbox(s, 0.6, 5.95, 12.1, 0.7, [[("Agent loop: ", True), ("LangGraph state machine connecting M2–M6. Kafka, Airflow + dbt and Great "
                                                              "Expectations remain planned replacements for the lightweight stand-ins.",
                                                              False)]], size=13)

# ------------------------------------------------------------------ 12. results 1: offline benchmark
s = S[11]
b = body(s)
b.left, b.top, b.width, b.height = I(0.92), I(1.45), I(11.5), I(1.4)
fill(b.text_frame, [
    f"Fault-injection benchmark: 7 injected faults × {BENCH['trials']} trials per system; fixes scored against the clean batch "
    f"(ground truth). Repair engine: offline playbook (deterministic, unlimited runs).",
    "B1 rule-based alerting · B2 anomaly detection without repair · B3 LLM-only repair (no retrieval, no validation) · "
    "Ours full loop · Ours-NM without memory.",
], size=14)
order = ["B1", "B2", "B3", "OURS", "OURS-NM"]
mets = [("Detection rate (%)", "detection_rate", "{:.1f}"), ("Time to detect (s)", "ttd_s", "{:.3f}"),
        ("Root-cause top-1 accuracy (%)", "rca_top1", "{:.1f}"), ("Fix success rate (%)", "fix_success", "{:.1f}"),
        ("False-deployment rate (%)", "false_deploy", "{:.1f}"), ("Mean time to repair (s)", "mttr_s", "{:.2f}"),
        ("Unknown fault escalated (%)", "unsafe_escalated", "{:.0f}")]
rows = [["Metric", "B1", "B2", "B3", "Ours", "Ours-NM"]]
for lab, key, fmt in mets:
    rows.append([lab] + [("n/a" if sm[o][key] is None else fmt.format(sm[o][key])) for o in order])
table(s, 0.92, 2.95, 11.5, rows, [3.4, 1.2, 1.2, 1.2, 1.2, 1.3], size=13, row_h=0.38, align_right=(1, 2, 3, 4, 5))
textbox(s, 0.92, 6.1, 11.5, 0.7, ["Ours repairs every catalogued fault with no false deployment and always escalates the unknown "
                                  "fault; B1 misses all silent faults; B3 deploys the unknown fix without review. Offline, repair "
                                  "time is dominated by the sandbox and the 4-stage canary."], size=13)

# ------------------------------------------------------------------ 13. results 2: real NYC TLC data
s = S[12]
set_title(s, "Experiments and Results (contd.) – Real NYC TLC Data")
remove(body(s))
rs_ = REAL["summary"]
textbox(s, 0.6, 1.45, 12.1, 0.6, [[("Data: ", True), ("NYC TLC yellow-taxi trips, January 2024 (2.73 M valid of 2.96 M records; "
                                                        "7.8% outside the contract dropped at the source), replayed in 15-minute "
                                                        f"windows. Same 7 faults × {REAL['trials']} trials, offline engine.", False)]],
        size=13)
rows = [["Metric", "B1", "B2", "B3", "Ours", "Ours-NM"]]
for lab, key, fmt in [("Detection rate (%)", "detection_rate", "{:.1f}"), ("Fix success rate (%)", "fix_success", "{:.1f}"),
                      ("False-deployment rate (%)", "false_deploy", "{:.1f}"), ("Mean time to repair (s)", "mttr_s", "{:.2f}"),
                      ("Unknown fault escalated (%)", "unsafe_escalated", "{:.0f}")]:
    rows.append([lab] + [("n/a" if rs_[o][key] is None else fmt.format(rs_[o][key])) for o in order])
table(s, 0.6, 2.15, 12.1, rows, [3.4, 1.2, 1.2, 1.2, 1.2, 1.3], size=13, row_h=0.36, align_right=(1, 2, 3, 4, 5))
rows = [["Classifier on real data (trained on synthetic only)", "Accuracy (%)", "Unseen fault flagged (%)"]]
for name, key in (("Rules", "rules"), ("Learned + novelty guard", "learned"), ("Combined (used by the agent)", "combined")):
    rows.append([name, pct(CLFR[key]["accuracy"] * 100), pct(CLFR[key]["unknown_flagged"] * 100, 0)])
table(s, 0.6, 4.5, 12.1, rows, [6.1, 3.0, 3.0], size=13, row_h=0.34, align_right=(1, 2))
textbox(s, 0.6, 5.95, 12.1, 0.8, [REAL.get("finding", "")], size=13)

# ------------------------------------------------------------------ 14. results 3: learned classifier + Gemini repairs
s = S[13]
set_title(s, "Experiments and Results (contd.)")
remove(body(s))
textbox(s, 0.6, 1.45, 12.1, 0.35, [[("Learned fault classifier ", True),
                                    (f"(gradient-boosted trees, {CLF['features']} features; {CLF['n_train']} training / "
                                     f"{CLF['n_test']} test batches; unit-change fault never seen in training)", False)]], size=13)
rows = [["Classifier", "Accuracy (%)", "Macro F1", "Unseen fault flagged (%)"]]
for name, key in (("Rules", "rules"), ("Learned + novelty guard", "learned"), ("Combined (used by the agent)", "combined")):
    r = CLF[key]
    rows.append([name, pct(r["accuracy"] * 100), f"{r['macro_f1']:.3f}", pct(r["unknown_flagged"] * 100, 0)])
table(s, 0.6, 1.85, 12.1, rows, [4.5, 2.4, 2.4, 2.8], size=13, row_h=0.36, align_right=(1, 2, 3))
gs_b3, gs_o = gsum.get("B3", {}), gsum.get("OURS", {})
textbox(s, 0.6, 3.45, 12.1, 0.35, [[("Repairs written by Gemini ", True),
                                    (f"({GEM.get('model')}; B3 {GEM.get('trials_b3', 1)} trial, Ours "
                                     f"{GEM.get('trials_ours', 2)} trials per fault; free-tier quota)", False)]], size=13)
rows = [["System", "Fix success (%)", "False deployments (%)", "Unknown fault escalated (%)", "Patches by Gemini", "MTTR (s)"]]
for name, g in (("B3: LLM-only (no retrieval, no validation)", gs_b3), ("Ours: full loop with RAG + validation", gs_o)):
    rows.append([name, pct(g.get("fix_success")), pct(g.get("false_deploy")), pct(g.get("unsafe_escalated"), 0),
                 g.get("gemini_patches", "n/a"), pct(g.get("mttr_s"), 2)])
table(s, 0.6, 3.85, 12.1, rows, [4.2, 1.6, 1.9, 2.0, 1.4, 1.0], size=12, row_h=0.42, align_right=(1, 2, 3, 4, 5))
textbox(s, 0.6, 5.35, 12.1, 1.4, [GEM.get("finding", "")], size=13)

# ------------------------------------------------------------------ 15. results 4: live runs
s = S[14]
set_title(s, "Experiments and Results (contd.)")
remove(body(s))
NAMES = {"schema_rename": "Column rename", "type_change": "Type change", "null_spike": "Null spike",
         "duplicate_keys": "Duplicate keys", "late_arriving": "Late-arriving data", "contract_change": "Contract change",
         "unit_change (human-approved)": "Unit change (unknown fault)",
         "schema_rename recurrence (memory)": "Column rename (recurrence)",
         "null_spike + canary drill (rollback, approved retry)": "Null spike + rollback drill"}
rows = [["Live scenario", "Classified as", "Detect (ms)", "Fix source", "Confidence", "Repair (s)", "Outcome"]]
for r in RUNS["rows"]:
    out = "autonomous" if r["resolution"] == "autonomous" else "human-approved"
    if "rollback" in r["scenario"]:
        out = "rolled back, then approved"
    rows.append([NAMES.get(r["scenario"], r["scenario"]), r["class"], f"{r['ttd_ms']:.0f}", r["generator"],
                 f"{r['confidence']:.2f}", f"{r['mttr_s']:.1f}", out])
table(s, 0.6, 1.5, 12.1, rows, [2.7, 1.7, 1.1, 1.2, 1.2, 1.1, 2.4], size=12, row_h=0.38, align_right=(2, 4, 5))
textbox(s, 0.6, 5.45, 12.1, 1.3, [
    [("Summary: ", True), (f"{k['resolved']}/{k['incidents']} incidents resolved ({k['autonomous']} autonomously), mean repair "
                           f"time {k['mttr_s']:.1f} s, mean detection {k['ttd_ms']:.0f} ms after batch arrival.", False)],
    [("Safety: ", True), ("the unknown fault was escalated instead of deployed; the drill failed the 1% canary check and was rolled "
                          "back automatically. ", False), ("Learning: ", True),
     ("the recurring rename was fixed from memory with no generation step.", False)],
], size=13)

# ------------------------------------------------------------------ 16. results 5: prototype screenshots
s = S[15]
set_title(s, "Experiments and Results (contd.) – Prototype")
remove(body(s))
shots = [("overview_crop", "Fig. 1  Overview: live pipeline lineage and telemetry"),
         ("incident_rename_crop", "Fig. 2  Incident: agent steps, diagnosis and code patch"),
         ("escalation_crop", "Fig. 3  Unknown fault escalated for human approval"),
         ("rollback_crop", "Fig. 4  Canary check failed: automatic rollback")]
iw, ih = 5.0, 2.2
for i, (f, cap) in enumerate(shots):
    col, row = i % 2, i // 2
    x = 1.0 + col * (iw + 1.33)
    y = 1.45 + row * (ih + 0.5)
    s.shapes.add_picture(str(CAP / f"{f}.png"), I(x + (iw - ih * 1.6) / 2), I(y), I(ih * 1.6), I(ih))
    textbox(s, x, y + ih + 0.02, iw, 0.3, [cap], size=12, align=PP_ALIGN.CENTER)

# ------------------------------------------------------------------ 16. conclusion and future work (status, not a conclusion)
fill(body(S[16]).text_frame, [
    [("Status at Review 3", True)],
    ("The full agent loop runs on a live pipeline and was evaluated on synthetic and real NYC TLC data.", 1),
    ("Added since Review 2: RAG memory (embeddings + FAISS), a learned fault classifier, Gemini repair evaluation, real-data evaluation.", 1),
    ("Safety mechanisms (sandbox, differential validation, canary rollback, human escalation) work as designed.", 1),
    [("Future work (upcoming reviews)", True)],
    ("Larger Gemini benchmark (paid quota) with retrieval and validation ablations; more months of real TLC data.", 1),
    ("Integration with Airflow, dbt, Kafka and Great Expectations; SQL / dbt-model patches.", 1),
    ("Retrain the learned classifier on real data (synthetic-only training drops it to 85% there); conference paper.", 1),
], size=18)

# ------------------------------------------------------------------ 17. outcome achieved (template text + status)
status = {"Patent": "Not applicable", "International Conference": "Manuscript in preparation",
          "Journal": "Not yet", "Start-up": "Not applicable", "Others": "Working prototype and benchmark"}
for p in body(S[17]).text_frame.paragraphs:
    txt = "".join(r.text for r in p.runs).strip()
    for key, st in status.items():
        if txt.startswith(key):
            sz = p.runs[0].font.size
            run(p, f"  :  {st}", sz.pt if sz is not None else 20, bold=True)
            break

# ------------------------------------------------------------------ 18/19. references
REFS = [
    'Y. Chen, M. Shetty, G. Somashekar, M. Ma, Y. Simmhan, J. Mace, C. Bansal, R. Wang, and S. Rajmohan, "AIOpsLab: A Holistic Framework to Evaluate AI Agents for Enabling Autonomous Clouds," in Proc. 8th Conf. on Machine Learning and Systems (MLSys), 2025.',
    'M. Shetty, Y. Chen, G. Somashekar, M. Ma, Y. Simmhan, X. Zhang, J. Mace, D. Vandevoorde, P. Las-Casas, S. M. Gupta, S. Nath, C. Bansal, and S. Rajmohan, "Building AI Agents for Autonomous Clouds: Challenges and Design Principles," in Proc. 15th ACM Symp. on Cloud Computing (SoCC), 2024.',
    'Y. Chen, H. Xie, M. Ma, Y. Kang, X. Gao, L. Shi, Y. Cao, X. Gao, H. Fan, M. Wen, J. Zeng, S. Ghosh, X. Zhang, C. Zhang, Q. Lin, S. Rajmohan, D. Zhang, and T. Xu, "Automatic Root Cause Analysis via Large Language Models for Cloud Incidents," in Proc. 19th European Conf. on Computer Systems (EuroSys), 2024, pp. 674-688.',
    'T. Ahmed, S. Ghosh, C. Bansal, T. Zimmermann, X. Zhang, and S. Rajmohan, "Recommending Root-Cause and Mitigation Steps for Cloud Incidents using Large Language Models," in Proc. 45th Int. Conf. on Software Engineering (ICSE), 2023.',
    'E. Breck, N. Polyzotis, S. Roy, S. E. Whang, and M. Zinkevich, "Data Validation for Machine Learning," in Proc. Conf. on Systems and Machine Learning (SysML), 2019.',
    'S. Schelter, D. Lange, P. Schmidt, M. Celikel, F. Biessmann, and A. Grafberger, "Automating Large-Scale Data Quality Verification," Proc. VLDB Endowment, vol. 11, no. 12, pp. 1781-1794, 2018.',
    'C. S. Xia, Y. Wei, and L. Zhang, "Automated Program Repair in the Era of Large Pre-Trained Language Models," in Proc. 45th Int. Conf. on Software Engineering (ICSE), 2023.',
    'C. E. Jimenez, J. Yang, A. Wettig, S. Yao, K. Pei, O. Press, and K. Narasimhan, "SWE-bench: Can Language Models Resolve Real-World GitHub Issues?," in Proc. Int. Conf. on Learning Representations (ICLR), 2024.',
    'P. Lewis, E. Perez, A. Piktus, F. Petroni, V. Karpukhin, N. Goyal, H. Küttler, M. Lewis, W. Yih, T. Rocktäschel, S. Riedel, and D. Kiela, "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks," in Advances in Neural Information Processing Systems (NeurIPS), vol. 33, 2020, pp. 9459-9474.',
    'N. Shinn, F. Cassano, E. Berman, A. Gopinath, K. Narasimhan, and S. Yao, "Reflexion: Language Agents with Verbal Reinforcement Learning," in Advances in Neural Information Processing Systems (NeurIPS), vol. 36, 2023.',
    'J. Johnson, M. Douze, and H. Jégou, "Billion-Scale Similarity Search with GPUs," IEEE Trans. on Big Data, vol. 7, no. 3, pp. 535-547, 2021.',
    'J. H. Friedman, "Greedy Function Approximation: A Gradient Boosting Machine," Annals of Statistics, vol. 29, no. 5, pp. 1189-1232, 2001.',
    'M. M. Breunig, H.-P. Kriegel, R. T. Ng, and J. Sander, "LOF: Identifying Density-Based Local Outliers," in Proc. ACM SIGMOD Int. Conf. on Management of Data, 2000, pp. 93-104.',
    'F. T. Liu, K. M. Ting, and Z.-H. Zhou, "Isolation Forest," in Proc. 8th IEEE Int. Conf. on Data Mining (ICDM), 2008, pp. 413-422.',
    'NYC Taxi & Limousine Commission, "TLC Trip Record Data." [Online]. Available: https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page',
]
for n, idx in enumerate((18, 19)):
    s = S[idx]
    if n == 1:
        set_title(s, "References (contd.)")
    ph = next(sh for sh in s.shapes if sh.name == "Rectangle 3")
    ph.left, ph.top, ph.width, ph.height = I(0.6), I(1.5), I(12.1), I(5.3)
    chunk, start = (REFS[:8], 1) if n == 0 else (REFS[8:], 9)
    tf = ph.text_frame
    tf.clear()
    tf.auto_size = MSO_AUTO_SIZE.NONE
    for i, ref in enumerate(chunk):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        run(p, f"[{start + i}] {ref}", 14)
        p.space_after = Pt(4)
        pPr = p._p.get_or_add_pPr()
        pPr.set("marL", "0")
        pPr.set("indent", "0")
        set_bu_none(p)

prs.save(str(OUT))
print("saved", OUT, len(prs.slides), "slides")


