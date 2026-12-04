"""Package the project into release/SHPA_Self_Healing_Pipeline_Agent.zip.

    python scripts/make_release.py      (build the console first: cd frontend; npm run build)

Includes the built console (frontend/dist), the trained classifier and the benchmark results so the target machine
only needs Python. Leaves out .env (your API key), .venv, node_modules, .git and runtime data.
"""
import os
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "release" / "SHPA_Self_Healing_Pipeline_Agent.zip"
SKIP_DIRS = {".venv", ".git", "node_modules", "__pycache__", "release", ".claude", "data"}

if not (ROOT / "frontend" / "dist" / "index.html").exists():
    raise SystemExit("frontend/dist is missing: run `npm run build` in frontend/ first")
OUT.parent.mkdir(exist_ok=True)
n = 0
with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
    for dp, dns, fns in os.walk(ROOT):
        dns[:] = [d for d in dns if d not in SKIP_DIRS]
        for f in fns:
            if f == ".env" or f.endswith((".pyc", ".tsbuildinfo")):
                continue
            p = Path(dp) / f
            z.write(p, Path("SHPA") / p.relative_to(ROOT))
            n += 1
    for f in (ROOT / "data" / "bench").glob("*.json"):
        if not f.name.startswith("_"):
            z.write(f, Path("SHPA") / "data" / "bench" / f.name)
            n += 1
print(f"{OUT}  ({n} files, {OUT.stat().st_size / 1e6:.1f} MB)")


