"""M5 - sandboxed execution of candidate patches.

Two layers of protection:
  1. static policy check on the AST (imports, dangerous names, dunder access, I/O)
  2. execution in a separate isolated interpreter (python -I) with restricted
     builtins, an import whitelist and a hard timeout
"""
from __future__ import annotations

import ast
import pickle
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WORKER = Path(__file__).with_name("sandbox_worker.py")
ALLOWED_IMPORTS = {"pandas", "numpy", "re", "math", "datetime", "difflib", "json"}
FORBIDDEN_NAMES = {"exec", "eval", "compile", "open", "__import__", "globals", "locals", "vars",
                   "input", "breakpoint", "os", "sys", "subprocess", "socket", "shutil", "pathlib",
                   "importlib", "pickle", "builtins", "getattr", "setattr", "delattr"}


def static_check(source: str) -> dict:
    issues: list[str] = []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return {"ok": False, "issues": [f"SyntaxError line {exc.lineno}: {exc.msg}"]}
    has_transform = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] not in ALLOWED_IMPORTS:
                    issues.append(f"import of '{a.name}' not allowed")
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] not in ALLOWED_IMPORTS:
                issues.append(f"import from '{node.module}' not allowed")
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            issues.append(f"use of '{node.id}' not allowed")
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__") and node.attr != "__name__":
            issues.append(f"dunder attribute access '{node.attr}' not allowed")
        elif isinstance(node, ast.Attribute) and node.attr in ("to_csv", "to_parquet", "to_pickle", "to_sql",
                                                               "read_csv", "read_parquet", "read_pickle"):
            issues.append(f"I/O call '{node.attr}' not allowed")
        elif isinstance(node, ast.FunctionDef) and node.name == "transform":
            has_transform = len(node.args.args) == 2
    if not has_transform:
        issues.append("module must define transform(raw, ctx)")
    return {"ok": not issues, "issues": sorted(set(issues))}


def run(variants: dict[str, str], inputs: list[dict], timeout_s: float = 30.0) -> dict:
    """Execute every variant on every input in one isolated worker process."""
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="shpa_sbx_") as tmp:
        job = Path(tmp)
        with open(job / "job.pkl", "wb") as fh:
            pickle.dump({"variants": variants, "inputs": inputs}, fh)
        try:
            proc = subprocess.run([sys.executable, "-I", str(WORKER), str(job)], cwd=tmp,
                                  capture_output=True, text=True, timeout=timeout_s)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"sandbox timeout after {timeout_s:.0f}s",
                    "wall_s": round(time.perf_counter() - t0, 2), "results": {}}
        res_path = job / "result.pkl"
        if proc.returncode != 0 or not res_path.exists():
            return {"ok": False, "error": f"sandbox worker exited {proc.returncode}: {proc.stderr[-600:]}",
                    "wall_s": round(time.perf_counter() - t0, 2), "results": {}}
        with open(res_path, "rb") as fh:
            results = pickle.load(fh)
    return {"ok": True, "error": None, "wall_s": round(time.perf_counter() - t0, 2), "results": results}


