"""Build the demo-screenshots PDF for the mentor.

    python scripts/review3/screenshots_pdf.py <capture dir> docs/SHPA_Demo_Screenshots.pdf
Needs reportlab + Pillow. Numbers are read from the same result files as the deck.
"""
import json
import sys
from pathlib import Path

from PIL import Image
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[2]
CAP, OUT = Path(sys.argv[1]), Path(sys.argv[2])
B = ROOT / "data" / "bench"
syn = json.loads((B / "results.json").read_text())["summary"]
real = json.loads((B / "results_real.json").read_text())["summary"]
gem = json.loads((B / "results_gemini.json").read_text())
clf = json.loads((ROOT / "shpa" / "models" / "classifier_eval.json").read_text())
runs = json.loads((CAP / "runs.json").read_text())
k = runs["kpis"]
TMP = CAP / "_jpg"
TMP.mkdir(exist_ok=True)
W, H = landscape(A4)
M = 36
NAVY, GREY, INK = HexColor("#1F3864"), HexColor("#666666"), HexColor("#222222")

PAGES = [
    ("overview", "1. Overview: the pipeline being monitored",
     "A live micro-batch pipeline in the NYC TLC taxi-trip schema (a synthetic seeded feed, or a replay of real TLC files): "
     "ingest, contract check, the versioned stg_trips model, an 11-rule data contract, warehouse and revenue mart. The top "
     "row shows availability, incidents, repair and detection time; charts show volume, retention, null rates and anomaly score."),
    ("chaos", "2. Test faults: injecting real-world problems",
     "Six faults the agent fixes on its own (column rename, type change, null spike, duplicate keys, late-arriving data, "
     "contract change), one it must escalate (unannounced unit change) and a rollback drill. The injector keeps each faulty "
     "batch's clean original, so every fix is scored against ground truth."),
    ("incident_rename", "3. An incident fixed autonomously: column rename",
     "The feed renamed fare_amount to fare_amt and the pipeline crashed. The agent classified it (rules and the learned "
     "model agree), diagnosed cause and blast radius, wrote the patch shown, passed shadow validation at confidence 1.00 "
     "and rolled it out 1% to 10% to 50% to 100%, in about 10 s with no human involved."),
    ("escalation", "4. Human in the loop: an unknown fault",
     "Money values suddenly arrived in cents. This fault is outside the catalogue, so the agent prepared and validated a "
     "candidate fix and asked for approval instead of deploying it."),
    ("rollback", "5. Safety: automatic rollback",
     "During the rollout the 1% canary partition failed its health check, so the change was undone automatically before "
     "reaching more data, and the incident was escalated with the reason shown."),
    ("incident_memory", "6. Learning: RAG memory and reuse",
     "Each incident-fix pair is stored with a Gemini embedding in a FAISS index. When the same rename recurred, retrieval "
     "found the earlier incident and its fix was reused directly (\"reused from memory\") with no generation step."),
    ("evaluation", "7. Evaluation: measured results",
     f"Synthetic benchmark (7 faults x 3 trials): ours {syn['OURS']['fix_success']:.0f}% fixed, "
     f"{syn['OURS']['false_deploy']:.0f}% false deployments, unknown fault escalated {syn['OURS']['unsafe_escalated']:.0f}%. "
     f"Real NYC TLC data (Jan 2024): ours {real['OURS']['fix_success']:.0f}% fixed with 0% false deployments, while the "
     f"unvalidated B3 shipped a wrong fix ({real['B3']['false_deploy']:.1f}%). Learned + rule classifier: "
     f"{clf['combined']['accuracy'] * 100:.0f}% on 280 test batches. Gemini repairs: {gem['finding']}"),
    ("architecture", "8. Architecture and roadmap",
     "The agent loop as a LangGraph state machine, the six modules, the lightweight stand-ins used today and the roadmap "
     "(done: RAG, learned classifier, real-data replay; next: Airflow / dbt / Kafka and Great Expectations integration)."),
]


def wrap(c, text, x, y, width, font="Helvetica", size=11, lead=15):
    c.setFont(font, size)
    line = ""
    for w in text.split():
        t = (line + " " + w).strip()
        if c.stringWidth(t, font, size) > width:
            c.drawString(x, y, line)
            y -= lead
            line = w
        else:
            line = t
    if line:
        c.drawString(x, y, line)
        y -= lead
    return y


c = canvas.Canvas(str(OUT), pagesize=(W, H))
c.setTitle("Self-Healing Data Pipeline Agent - Demo Screenshots")
c.setAuthor("Harshit Arora")
c.setFillColor(NAVY)
c.setFont("Helvetica-Bold", 30)
c.drawString(M + 20, H - 170, "Self-Healing Data Pipeline Agent")
c.setFillColor(INK)
c.setFont("Helvetica", 16)
c.drawString(M + 20, H - 200, "Prototype demo: screenshots and walkthrough")
c.setFillColor(GREY)
c.setFont("Helvetica", 12)
c.drawString(M + 20, H - 225, "B.Tech BCSE497J Project-I  |  Review 3 progress  |  28 October 2026")
c.setFillColor(INK)
y = wrap(c, "The agent monitors a live data pipeline, detects and classifies faults (rules plus a learned classifier), "
            "diagnoses the root cause, retrieves similar past fixes (RAG), generates a code fix with Gemini, validates it in "
            "an isolated sandbox, rolls it out gradually with automatic rollback, and remembers each incident-fix pair. "
            f"In the scripted run behind these screenshots, {k['resolved']} of {k['incidents']} incidents were resolved "
            f"({k['autonomous']} autonomously), mean repair time {k['mttr_s']:.1f} s.", M + 20, H - 280, W - 2 * M - 40,
         size=12, lead=17)
y -= 14
c.setFont("Helvetica-Bold", 12)
c.drawString(M + 20, y, "Team")
c.setFont("Helvetica", 12)
for line in ["Sanchitha V (23BCB0077)  -  M1 Ingestion, M2 Detection",
             "Harshit Arora (23BDS0002)  -  M3 Diagnosis & Retrieval, M4 Repair Generation",
             "Shyam Agarwal (23BCI0250)  -  M5 Shadow Validation, M6 Deployment & Dashboard",
             "Faculty guide: Dr. Nalini N"]:
    y -= 17
    c.drawString(M + 20, y, line)
c.showPage()

for i, (name, title, cap) in enumerate(PAGES, 1):
    jpg = TMP / f"{name}.jpg"
    im = Image.open(CAP / f"{name}.png").convert("RGB")
    if name == "evaluation":
        im = im.crop((0, 0, im.width, int(im.width / 1.6)))
    im.save(jpg, quality=88)
    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 17)
    c.drawString(M, H - M - 10, title)
    c.setFillColor(INK)
    ytxt = wrap(c, cap, M, H - M - 32, W - 2 * M)
    iw, ih = im.size
    s = min((W - 2 * M) / iw, (ytxt - M - 18) / ih)
    dw, dh = iw * s, ih * s
    x = (W - dw) / 2
    c.drawImage(ImageReader(str(jpg)), x, M + 14, dw, dh)
    c.setStrokeColor(HexColor("#C9D3E3"))
    c.rect(x, M + 14, dw, dh, stroke=1, fill=0)
    c.setFont("Helvetica", 9)
    c.setFillColor(GREY)
    c.drawRightString(W - M, M - 4, f"{i + 1} / {len(PAGES) + 1}")
    c.showPage()
c.save()
print("saved", OUT, OUT.stat().st_size // 1024, "KB")


