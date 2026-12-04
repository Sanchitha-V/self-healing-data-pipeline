"""Sandbox worker - runs in a separate, isolated Python process (python -I).

Reads job.pkl from the job directory: {"variants": {name: source}, "inputs": [{"raw", "ctx"}]}
Writes result.pkl: {name: [{"ok", "error", "out", "ms"}, ...]}

Candidate code gets a restricted builtins table and an import hook that only
allows a small whitelist of modules. The parent process enforces a timeout.
"""
import builtins
import pickle
import sys
import time
import traceback
from pathlib import Path

ALLOWED_MODULES = {"pandas", "numpy", "re", "math", "datetime", "difflib", "json"}
BLOCKED_BUILTINS = {"open", "exec", "eval", "compile", "input", "breakpoint", "exit", "quit",
                    "help", "globals", "locals", "vars", "memoryview", "__loader__", "__spec__"}

_real_import = builtins.__import__


def _guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
    root = name.split(".")[0]
    caller = (globals or {}).get("__name__", "")
    # imports made *inside* pandas/numpy themselves are fine; only candidate code is restricted
    if caller == "candidate" and root not in ALLOWED_MODULES:
        raise ImportError(f"import of '{name}' is not allowed in the sandbox")
    return _real_import(name, globals, locals, fromlist, level)


def main(job_dir: str) -> None:
    job_path = Path(job_dir)
    with open(job_path / "job.pkl", "rb") as fh:
        job = pickle.load(fh)

    import numpy as np  # noqa: F401  (pre-import so candidates pay no import cost)
    import pandas as pd

    safe_builtins = {k: getattr(builtins, k) for k in dir(builtins) if k not in BLOCKED_BUILTINS}
    safe_builtins["__import__"] = _guarded_import

    results = {}
    for name, source in job["variants"].items():
        runs = []
        try:
            ns = {"__builtins__": safe_builtins, "__name__": "candidate"}
            exec(compile(source, f"<{name}>", "exec"), ns)
            fn = ns["transform"]
        except Exception as exc:
            err = {"type": type(exc).__name__, "message": str(exc)[:300],
                   "traceback": traceback.format_exc().splitlines()[-4:]}
            results[name] = [{"ok": False, "error": err, "out": None, "ms": 0.0} for _ in job["inputs"]]
            continue
        for item in job["inputs"]:
            t0 = time.perf_counter()
            try:
                out = fn(item["raw"].copy(), dict(item["ctx"]))
                if not isinstance(out, pd.DataFrame):
                    raise TypeError(f"transform returned {type(out).__name__}, expected DataFrame")
                runs.append({"ok": True, "error": None, "out": out, "ms": (time.perf_counter() - t0) * 1000})
            except Exception as exc:
                runs.append({"ok": False, "out": None, "ms": (time.perf_counter() - t0) * 1000,
                             "error": {"type": type(exc).__name__, "message": str(exc)[:300],
                                       "traceback": traceback.format_exc().splitlines()[-4:]}})
        results[name] = runs

    with open(job_path / "result.pkl", "wb") as fh:
        pickle.dump(results, fh)


if __name__ == "__main__":
    main(sys.argv[1])


