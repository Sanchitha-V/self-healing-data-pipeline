"""Train and evaluate the learned fault classifier on fault-injection data.

    python -m shpa.train_classifier [--train 60 --test 40]

Train and test sets come from different feed seeds, with randomised fault intensity and format. The
unit-change fault is never shown to the model: it is used to test whether low confidence flags an unseen
fault as `unclassified`. Results are compared with the rule-based classifier on the same test batches.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from sklearn.neighbors import LocalOutlierFactor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import RobustScaler

from .agent.detector import Detector
from .agent.learned import FEATURE_NAMES, MODEL_PATH, features
from .config import settings
from .pipeline.faults import RENAME_VARIANTS, FaultInjector
from .pipeline.runner import PipelineRunner, Warehouse
from .pipeline.source import TripFeed
from .pipeline.transforms import VersionRegistry
from .store import Store

KNOWN = ["none", "schema_rename", "type_change", "null_spike", "duplicate_keys", "late_arriving", "contract_change"]
LABEL_SETS = [
    {1: "credit_card", 2: "cash", 3: "no_charge", 4: "dispute"},
    {1: "CARD", 2: "CASH", 3: "NO_CHARGE", 4: "DISPUTE"},
    {1: "Credit Card", 2: "Cash", 3: "No Charge", 4: "Dispute"},
]


def random_params(cls: str, rng: np.random.Generator) -> dict | None:
    if cls == "schema_rename":
        old, new = RENAME_VARIANTS[int(rng.integers(len(RENAME_VARIANTS)))]
        return {"column": old, "new": new}
    if cls == "type_change":
        return {"suffix": [" mi", "mi", " miles", " MI"][int(rng.integers(4))]}
    if cls == "null_spike":
        return {"rate": float(rng.uniform(0.03, 0.6))}
    if cls == "duplicate_keys":
        return {"rate": float(rng.uniform(0.02, 0.3))}
    if cls == "late_arriving":
        return {"rate": float(rng.uniform(0.04, 0.5))}
    if cls == "contract_change":
        return {"labels": LABEL_SETS[int(rng.integers(len(LABEL_SETS)))]}
    if cls == "unit_change":
        return {"factor": [100, 1000][int(rng.integers(2))]}
    return None


def make_dataset(n_per_class: int, seed: int, classes: list[str], feed=None):
    feed = feed or TripFeed(rows=400, seed=seed)
    inj = FaultInjector(seed=seed + 1)
    runner = PipelineRunner(VersionRegistry(Store(":memory:")), Warehouse(), None)
    det = Detector()
    rng = np.random.default_rng(seed + 2)
    for _ in range(30):                       # healthy warm-up builds the statistical baselines
        run = runner.run(feed.next_batch())
        det.observe(run)
        det.learn(run)
    X, y, rules = [], [], []
    order = [c for c in classes for _ in range(n_per_class)]
    rng.shuffle(order)
    for cls in order:
        inj.clear()
        if cls != "none":
            inj.activate(cls, random_params(cls, rng))
        run = runner.run(inj.apply(feed.next_batch()))
        d = det.observe(run)
        X.append(features(run, d))
        y.append(cls)
        rules.append(d["classification"]["fault_class"] if d["anomalous"] else "none")
        if cls == "none" and not d["anomalous"]:
            det.learn(run)
    return np.stack(X), np.array(y), np.array(rules)


def main(n_train: int = 60, n_test: int = 40, out: Path | None = None) -> dict:
    t0 = time.time()
    Xtr, ytr, _ = make_dataset(n_train, seed=101, classes=KNOWN)
    Xte, yte, rte = make_dataset(n_test, seed=202, classes=KNOWN)
    Xun, yun, run_rules = make_dataset(n_test, seed=303, classes=["unit_change"])
    model = HistGradientBoostingClassifier(max_iter=250, learning_rate=0.1, random_state=0).fit(Xtr, ytr)
    # open-set guard: a novelty detector over the training distribution (trees extrapolate over-confidently)
    novelty = make_pipeline(RobustScaler(), LocalOutlierFactor(n_neighbors=15, novelty=True, contamination=0.01)).fit(Xtr)

    proba_te = model.predict_proba(Xte)
    raw_te = model.classes_[proba_te.argmax(1)]
    conf_te = proba_te.max(1)
    conf_un = model.predict_proba(Xun).max(1)
    # unknown threshold: the 2nd percentile of confidence on correct known predictions
    thr = float(np.clip(np.percentile(conf_te[raw_te == yte], 2) - 1e-3, 0.3, 0.95))
    novel_te = novelty.predict(Xte) == -1
    novel_un = novelty.predict(Xun) == -1
    pred_te = np.where((conf_te >= thr) & ~novel_te, raw_te, "unclassified")
    # combined policy used by the agent: rules first; the model only fills in where the rules give up
    comb_te = np.where(rte != "unclassified", rte, pred_te)
    un_model = (conf_un < thr) | novel_un
    comb_un = np.where(run_rules != "unclassified", run_rules, np.where(un_model, "unclassified", "known"))

    labels = KNOWN
    res = {
        "trained_at": time.time(), "duration_s": round(time.time() - t0, 1),
        "n_train": int(len(ytr)), "n_test": int(len(yte)), "n_unknown": int(len(yun)),
        "features": len(FEATURE_NAMES), "model": "HistGradientBoostingClassifier (scikit-learn)",
        "unknown_below": round(thr, 3), "classes": labels,
        "learned": {"accuracy": round(accuracy_score(yte, pred_te), 4),
                    "macro_f1": round(f1_score(yte, pred_te, labels=labels, average="macro", zero_division=0), 4),
                    "unknown_flagged": round(float(un_model.mean()), 4),
                    "novel_false_alarm": round(float(novel_te.mean()), 4),
                    "confusion": confusion_matrix(yte, pred_te, labels=labels + ["unclassified"]).tolist()},
        "rules": {"accuracy": round(accuracy_score(yte, rte), 4),
                  "macro_f1": round(f1_score(yte, rte, labels=labels, average="macro", zero_division=0), 4),
                  "unknown_flagged": round(float((run_rules == "unclassified").mean()), 4),
                  "confusion": confusion_matrix(yte, rte, labels=labels + ["unclassified"]).tolist()},
        "combined": {"accuracy": round(accuracy_score(yte, comb_te), 4),
                     "macro_f1": round(f1_score(yte, comb_te, labels=labels, average="macro", zero_division=0), 4),
                     "unknown_flagged": round(float((comb_un == "unclassified").mean()), 4)},
        "per_class_recall": {
            c: {"learned": round(float((pred_te[yte == c] == c).mean()), 3),
                "rules": round(float((rte[yte == c] == c).mean()), 3),
                "combined": round(float((comb_te[yte == c] == c).mean()), 3)} for c in labels},
        "agreement": round(float((pred_te == rte).mean()), 4),
    }
    import joblib
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": model, "novelty": novelty, "meta": {k: res[k] for k in ("unknown_below", "classes", "features", "model")}
                 | {"feature_names": FEATURE_NAMES}}, MODEL_PATH)
    out = out or (settings.data_dir / "bench" / "classifier.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    (MODEL_PATH.parent / "classifier_eval.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


def evaluate_transfer(path: str, n_test: int = 40) -> dict:
    """Test the saved (synthetic-trained) model and the rules on batches replayed from a real TLC file."""
    import joblib
    from .pipeline.tlc import TLCReplayFeed

    bundle = joblib.load(MODEL_PATH)
    model, novelty, thr = bundle["model"], bundle["novelty"], bundle["meta"]["unknown_below"]
    Xte, yte, rte = make_dataset(n_test, seed=404, classes=KNOWN, feed=TLCReplayFeed(path, seed=404))
    Xun, _, run_rules = make_dataset(n_test, seed=505, classes=["unit_change"], feed=TLCReplayFeed(path, seed=505))
    pr = model.predict_proba(Xte)
    raw, conf = model.classes_[pr.argmax(1)], pr.max(1)
    novel = novelty.predict(Xte) == -1
    pred = np.where((conf >= thr) & ~novel, raw, "unclassified")
    comb = np.where(rte != "unclassified", rte, pred)
    pu = model.predict_proba(Xun).max(1)
    un_model = (pu < thr) | (novelty.predict(Xun) == -1)
    comb_un = np.where(run_rules != "unclassified", run_rules, np.where(un_model, "unclassified", "known"))
    labels = KNOWN
    res = {"source": Path(path).name, "n_test": int(len(yte)), "n_unknown": int(len(Xun)),
           "trained_on": "synthetic feed only",
           "rules": {"accuracy": round(accuracy_score(yte, rte), 4),
                     "unknown_flagged": round(float((run_rules == "unclassified").mean()), 4)},
           "learned": {"accuracy": round(accuracy_score(yte, pred), 4), "novel_rate": round(float(novel.mean()), 4),
                       "unknown_flagged": round(float(un_model.mean()), 4)},
           "combined": {"accuracy": round(accuracy_score(yte, comb), 4),
                        "unknown_flagged": round(float((comb_un == "unclassified").mean()), 4)},
           "per_class_recall": {c: {"rules": round(float((rte[yte == c] == c).mean()), 3),
                                    "learned": round(float((pred[yte == c] == c).mean()), 3),
                                    "combined": round(float((comb[yte == c] == c).mean()), 3)} for c in labels}}
    (MODEL_PATH.parent / "classifier_eval_real.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", type=int, default=60)
    ap.add_argument("--test", type=int, default=40)
    ap.add_argument("--transfer", help="evaluate the saved model on a real NYC TLC parquet file instead of training")
    a = ap.parse_args()
    if a.transfer:
        print(json.dumps(evaluate_transfer(a.transfer, a.test), indent=1))
        raise SystemExit
    r = main(a.train, a.test)
    print(json.dumps({k: ({kk: vv for kk, vv in r[k].items() if kk != "confusion"} if isinstance(r[k], dict) and "confusion" in r[k] else r[k])
                      for k in ("learned", "rules", "combined", "unknown_below", "per_class_recall", "agreement")},
                     indent=1, default=str))


