"""Start the agent runtime + operator console.

    python run.py              # http://127.0.0.1:8000
    python run.py --port 8010
    python run.py --fresh      # wipe pipeline state (incident memory is kept)
    python run.py --fresh --wipe-memory   # also forget learned fixes (clean demo start)
"""
import argparse
import shutil
import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parent

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--fresh", action="store_true", help="start from a clean pipeline state, keep memory")
    ap.add_argument("--wipe-memory", action="store_true", help="with --fresh: also delete learned incident-fix pairs")
    ap.add_argument("--reload", action="store_true", help="auto-reload on backend code changes")
    a = ap.parse_args()

    if a.fresh:
        data = ROOT / "data"
        for name in ("warehouse.duckdb", "warehouse.duckdb.wal"):
            (data / name).unlink(missing_ok=True)
        for sub in ("lake", "reports", "transforms", "logs"):
            shutil.rmtree(data / sub, ignore_errors=True)
        db = data / "shpa.db"
        if db.exists():
            import sqlite3
            con = sqlite3.connect(db)
            for t in ("runs", "incidents", "versions") + (("memory",) if a.wipe_memory else ()):
                con.execute(f"DELETE FROM {t}")
            con.commit()
            con.close()
        print("fresh start: pipeline state cleared, " + ("incident memory wiped" if a.wipe_memory else "incident memory kept"))

    if not (ROOT / "frontend" / "dist" / "index.html").exists():
        print("note: console not built yet - run `npm install && npm run build` in frontend/", file=sys.stderr)
    print(f"SHPA console -> http://{a.host}:{a.port}")
    uvicorn.run("shpa.api:app", host=a.host, port=a.port, reload=a.reload, log_level="warning")


