"""Drive a running console through the demo scenarios, record results and take screenshots.

Start a console first (its own data dir, port 8010), e.g.
    SHPA_DATA_DIR=<tmp> SHPA_GENERATOR=playbook SHPA_RETRIEVAL=dense python run.py --port 8010
then:
    python scripts/review3/capture.py <out dir>
Writes <out dir>/runs.json and full-resolution PNG screenshots (headless Edge, light theme, Expert view).
"""
import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

B = "http://127.0.0.1:8010"
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
EDGE = os.getenv("SHPA_BROWSER") or shutil.which("msedge") or shutil.which("google-chrome") or shutil.which("chromium") or r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def call(method, path):
    req = urllib.request.Request(B + path, method=method)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"{}")


def state():
    return call("GET", "/api/state")


def wait(pred, timeout=180):
    t = time.time()
    while time.time() - t < timeout:
        s = state()
        if pred(s):
            return s
        time.sleep(0.5)
    raise TimeoutError


def shot(name, route, mode="expert", w=1600, h=1000):
    """Screenshot and WAIT until the file exists (Edge writes it after its launcher exits)."""
    f = OUT / f"{name}.png"
    f.unlink(missing_ok=True)
    profile = tempfile.mkdtemp(prefix="edgeshot_")
    url = f"{B}/?mode={mode}&theme=light#/{route}"
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={profile}",
                    f"--window-size={w},{h}", "--force-device-scale-factor=2", "--virtual-time-budget=6000",
                    f"--screenshot={f}", url], timeout=60, capture_output=True)
    t = time.time()
    while not f.exists() and time.time() - t < 45:
        time.sleep(0.5)
    time.sleep(1)
    print("shot", name, f.exists(), flush=True)


def closed_after(t0):
    return lambda s: s["incident"] and s["incident"]["opened_at"] >= t0 and s["incident"].get("closed_at")


def opened_waiting(t0):
    return lambda s: s["incident"] and s["incident"]["opened_at"] >= t0 and s["awaiting"]


def record(s, label):
    inc = s["incident"]
    p = (inc.get("patches") or [{}])[-1]
    v = p.get("validation") or {}
    c = inc.get("canary") or {}
    row = {"scenario": label, "id": inc["id"], "class": inc["fault_class"], "status": inc["status"],
           "resolution": inc.get("resolution"), "ttd_ms": inc["time_to_detect_ms"], "mttr_s": inc.get("mttr_s"),
           "confidence": v.get("confidence"), "generator": p.get("generator"),
           "classifier": inc["classification"].get("source"), "retrieval": inc.get("retrieval_mode"),
           "canary": [(h["pct"], h["ok"]) for h in c.get("history", [])],
           "backfill_rows": (inc.get("backfill") or {}).get("rows"),
           "retrieved": [(r["incident_id"], r["similarity"]) for r in inc.get("retrieved", [])]}
    print(json.dumps(row), flush=True)
    return row


rows = []
wait(lambda s: s["warmed"], 90)
time.sleep(3)
for fault in ["schema_rename", "type_change", "null_spike", "duplicate_keys", "late_arriving", "contract_change"]:
    t0 = time.time()
    call("POST", f"/api/faults/{fault}")
    s = wait(closed_after(t0))
    rows.append(record(s, fault))
    if fault == "schema_rename":
        shot("incident_rename", f"incident/{s['incident']['id']}")
        shot("incident_simple", f"incident/{s['incident']['id']}", mode="simple")
    call("DELETE", "/api/faults/all")
    time.sleep(4)

t0 = time.time()
call("POST", "/api/faults/unit_change")
s = wait(opened_waiting(t0))
time.sleep(1)
shot("escalation", f"incident/{s['incident']['id']}")
call("POST", f"/api/incidents/{s['incident']['id']}/approve")
s = wait(closed_after(t0))
rows.append(record(s, "unit_change (human-approved)"))
call("DELETE", "/api/faults/all")
time.sleep(4)

call("POST", "/api/control/reset-code")
time.sleep(3)
t0 = time.time()
call("POST", "/api/faults/schema_rename")
s = wait(closed_after(t0))
rows.append(record(s, "schema_rename recurrence (memory)"))
shot("incident_memory", f"incident/{s['incident']['id']}")
call("DELETE", "/api/faults/all")
time.sleep(4)

t0 = time.time()
call("POST", "/api/faults/canary_regression")
call("POST", "/api/faults/null_spike")
s = wait(opened_waiting(t0))
shot("rollback", f"incident/{s['incident']['id']}")
call("POST", f"/api/incidents/{s['incident']['id']}/approve")
s = wait(closed_after(t0))
rows.append(record(s, "null_spike + canary drill (rollback, approved retry)"))
call("DELETE", "/api/faults/all")
time.sleep(6)

kpis = state()["kpis"]
(OUT / "runs.json").write_text(json.dumps({"rows": rows, "kpis": kpis}, indent=1))
shot("overview", "ops")
shot("overview_simple", "ops", mode="simple")
shot("chaos", "chaos")
shot("memory", "memory")
shot("evaluation", "eval", h=1700)
shot("architecture", "arch")
print("KPIS", json.dumps(kpis))


