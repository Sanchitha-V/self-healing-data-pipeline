"""M3 - incident memory and retrieval (RAG).

Every resolved (or escalated) incident is stored as an incident-fix pair. New incidents are matched against
memory; the hits are fed to the repair LLM as worked examples, and an exact recurrence on the same base code
reuses the stored fix directly.

Retrieval is dense when an embedding model is available: each pair is embedded (Gemini embeddings) and
searched by cosine similarity in a FAISS inner-product index over L2-normalised vectors. Offline, or for
pairs stored before embeddings were available, it falls back to TF-IDF over fault signatures; such pairs
are embedded lazily the next time an embedder is present.
"""
from __future__ import annotations

import json
import threading
import time
from typing import Callable

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from ..store import Store

try:
    import faiss  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    faiss = None

Embedder = Callable[[list[str]], list[list[float]]]


def signature(classification: dict, evidence: dict) -> str:
    parts = [f"class_{classification.get('fault_class', 'unknown')}"]
    exc = evidence.get("exception") or {}
    if exc:
        parts += [f"exc_{exc.get('type')}", exc.get("message", "")]
    diff = evidence.get("schema_diff") or {}
    parts += [f"missing_{c}" for c in diff.get("missing", [])]
    parts += [f"added_{a['column']}" for a in diff.get("added", [])]
    parts += [f"type_{t['column']}_{t['expected']}_to_{t['observed']}" for t in diff.get("type_changed", [])]
    parts += [f.get("name", "").replace("[", "_").replace("]", "") for f in evidence.get("failed_expectations", [])]
    parts += [f"metric_{d['metric']}" for d in evidence.get("metric_deltas", [])]
    return " ".join(p for p in parts if p)


def document(fault_class: str, diagnosis: str, signature_text: str, patch_summary: str = "") -> str:
    """Natural-language text that gets embedded: what failed, why, and how it was fixed."""
    return (f"Fault class: {fault_class}. Root cause: {diagnosis}. Signals: {signature_text}."
            + (f" Fix: {patch_summary}." if patch_summary else ""))


def _unit(v) -> np.ndarray:
    a = np.asarray(v, dtype="float32")
    n = np.linalg.norm(a)
    return a / n if n else a


class IncidentMemory:
    def __init__(self, store: Store, embedder: Embedder | None = None, dense_min: float = 0.6):
        self.store = store
        self.embedder = embedder
        self.dense_min = dense_min
        self._lock = threading.Lock()
        self.last_mode = "tfidf"

    @property
    def backend(self) -> str:
        if self.embedder is None:
            return "TF-IDF (offline)"
        return "dense embeddings + " + ("FAISS" if faiss is not None else "numpy") + " index"

    def _embed(self, texts: list[str]) -> list[list[float]] | None:
        if self.embedder is None or not texts:
            return None
        try:
            return self.embedder(texts)
        except Exception:
            return None

    def add(self, *, incident_id: str, fault_class: str, signature: str, diagnosis: str,
            patch_summary: str, base_source: str, patch_source: str, diff: str,
            outcome: str, mttr_s: float | None, generator: str) -> int:
        vecs = self._embed([document(fault_class, diagnosis, signature, patch_summary)])
        return self.store.add_memory({
            "incident_id": incident_id, "created_at": time.time(), "fault_class": fault_class,
            "signature": signature, "diagnosis": diagnosis, "patch_summary": patch_summary,
            "base_source": base_source, "patch_source": patch_source, "diff": diff,
            "outcome": outcome, "mttr_s": mttr_s, "generator": generator,
            "embedding": json.dumps(vecs[0]) if vecs else None,
        })

    def all(self) -> list[dict]:
        return self.store.memories()

    def _backfill(self, mems: list[dict]) -> None:
        missing = [m for m in mems if not m.get("embedding")]
        if not missing or self.embedder is None:
            return
        vecs = self._embed([document(m["fault_class"], m["diagnosis"], m["signature"], m["patch_summary"] or "")
                            for m in missing])
        if not vecs:
            return
        for m, v in zip(missing, vecs):
            m["embedding"] = json.dumps(v)
            self.store.set_memory_embedding(m["id"], m["embedding"])

    def search(self, query: str, k: int = 3, min_score: float = 0.12, query_text: str | None = None) -> list[dict]:
        mems = self.store.memories()
        if not mems:
            return []
        scores = None
        mode = "tfidf"
        if self.embedder is not None:
            with self._lock:
                self._backfill(mems)
            qv = self._embed([query_text or query])
            if qv and all(m.get("embedding") for m in mems):
                M = np.stack([_unit(json.loads(m["embedding"])) for m in mems])
                q = _unit(qv[0])[None, :]
                if faiss is not None:
                    index = faiss.IndexFlatIP(M.shape[1])
                    index.add(M)
                    sims, idx = index.search(q, min(k, len(mems)))
                    scores = {int(i): float(s) for s, i in zip(sims[0], idx[0]) if i >= 0}
                else:
                    sims = (M @ q.T).ravel()
                    scores = {i: float(sims[i]) for i in np.argsort(-sims)[:k]}
                mode = "dense"
                min_score = max(min_score, self.dense_min) if min_score > 0 else 0.0
        if scores is None:
            vec = TfidfVectorizer(token_pattern=r"[A-Za-z0-9_]+", sublinear_tf=True)
            X = vec.fit_transform([m["signature"] for m in mems] + [query])
            sims = cosine_similarity(X[-1], X[:-1]).ravel()
            scores = {i: float(sims[i]) for i in np.argsort(-sims)[:k]}
        self.last_mode = mode
        out = []
        for i, score in sorted(scores.items(), key=lambda t: -t[1]):
            if score < min_score:
                continue
            m = mems[i]
            out.append({
                "memory_id": m["id"], "incident_id": m["incident_id"], "fault_class": m["fault_class"],
                "similarity": round(score, 3), "retrieval": mode, "diagnosis": m["diagnosis"],
                "patch_summary": m["patch_summary"], "diff": m["diff"], "outcome": m["outcome"],
                "generator": m["generator"], "mttr_s": m["mttr_s"], "signature": m["signature"],
                "base_source": m["base_source"], "patch_source": m["patch_source"],
            })
        return out


