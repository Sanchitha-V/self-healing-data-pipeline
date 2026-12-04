"""The agent loop as a LangGraph state machine.

    detect -> diagnose -> retrieve -> generate -> validate --pass--> deploy --promoted--> learn
                                         ^            |                  |
                                         +--refine----+ (LLM, < N tries) +--rolled back--+
                                                      |                                  v
                                                      +--fail / unclassified------> escalate
                                                                                   (human gate)
                                                                         approve -> deploy
                                                                         reject  -> learn

Each node reads/writes the shared incident record and reports progress through
`svc.step(...)`, which the console renders live.
"""
from __future__ import annotations

import time
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from .diagnoser import build_evidence
from .memory import document, signature

STEPS = ["detect", "diagnose", "retrieve", "generate", "validate", "deploy", "learn"]


class AgentState(TypedDict, total=False):
    inc: dict
    run: dict
    detection: dict
    attempt: int
    patch: dict
    validation: dict
    retrieved_full: list
    route: str
    deploy_status: str


def _light_patch(p: dict) -> dict:
    return {k: v for k, v in p.items() if k != "source"} | {"source": p.get("source", "")}


def build_graph(svc: Any):
    s = svc.settings

    def detect(state: AgentState) -> AgentState:
        inc = state["inc"]
        cls = inc["classification"]
        svc.step(inc, "detect", "done",
                 f"{cls['title']} | classifier confidence {cls['confidence']:.2f} | "
                 f"{len(inc['signals'])} signal(s) | detected {inc['time_to_detect_ms']:.0f} ms after arrival")
        return {"attempt": 0}

    def diagnose(state: AgentState) -> AgentState:
        inc = state["inc"]
        svc.step(inc, "diagnose", "running", "Building evidence bundle and root-cause hypothesis")
        evidence = build_evidence(state["run"], state["detection"])
        diag = svc.diagnoser.diagnose(inc["classification"], evidence,
                                      use_llm=svc.use_llm and getattr(svc, "llm_diagnosis", True))
        inc["evidence"] = evidence
        inc["diagnosis"] = diag
        inc["status"] = "diagnosed"
        svc.step(inc, "diagnose", "done", diag["root_cause"], source=diag.get("source"))
        return {}

    def retrieve(state: AgentState) -> AgentState:
        inc = state["inc"]
        svc.step(inc, "retrieve", "running", "Searching incident memory")
        sig = signature(inc["classification"], inc["evidence"])
        qtext = document(inc["fault_class"], inc["diagnosis"]["root_cause"], sig)
        hits = svc.memory.search(sig, k=3, query_text=qtext) if svc.use_memory else []
        inc["signature"] = sig
        inc["retrieved"] = [{k: v for k, v in h.items() if k not in ("base_source", "patch_source")} for h in hits]
        best = hits[0] if hits else None
        inc["retrieval_mode"] = svc.memory.last_mode if hits else None
        svc.step(inc, "retrieve", "done",
                 f"{len(hits)} similar incident(s) ({svc.memory.last_mode}); best {best['incident_id']} @ {best['similarity']:.2f}"
                 if best else "No similar incidents in memory (cold start)")
        return {"retrieved_full": hits}

    def generate(state: AgentState) -> AgentState:
        inc = state["inc"]
        attempt = state.get("attempt", 0) + 1
        fb = (state.get("validation") or {}).get("feedback") if attempt > 1 else None
        svc.step(inc, "generate", "running",
                 f"Attempt {attempt}: " + ("refining with validator feedback" if fb else "generating repair"))
        patch = svc.generator.generate(
            incident_id=inc["id"], classification=inc["classification"], diagnosis=inc["diagnosis"],
            evidence=inc["evidence"], source=svc.registry.source(), retrieved=state.get("retrieved_full", []),
            use_llm=svc.use_llm, use_memory=svc.use_memory, feedback={"failed_checks": fb} if fb else None,
            signature=inc.get("signature"))
        patch["attempt"] = attempt
        inc["patches"].append(_light_patch(patch))
        if not patch.get("ok"):
            svc.step(inc, "generate", "failed", patch.get("error", "no patch produced"))
            return {"attempt": attempt, "patch": patch, "route": "escalate"}
        svc.step(inc, "generate", "done", f"{patch['summary']} ({patch['generator']}, {patch['latency_s']:.1f}s)",
                 generator=patch["generator"])
        return {"attempt": attempt, "patch": patch}

    def validate(state: AgentState) -> AgentState:
        inc, patch = state["inc"], state["patch"]
        svc.step(inc, "validate", "running", "Shadow-executing candidate in isolated sandbox")
        batch = state["run"]["_batch"]
        history = svc.runner.history(8, batch.batch_id, list(svc.healthy_ids))
        rep = svc.validator.validate(patch["source"], svc.registry.source(),
                                     {"raw": batch.raw, "ctx": batch.ctx}, history)
        inc["patches"][-1]["validation"] = rep
        unclassified = inc["fault_class"] == "unclassified"
        disagree = bool(inc["classification"].get("disagreement"))
        if rep["verdict"] == "pass" and not unclassified and not disagree:
            route = "deploy"
        elif (rep["verdict"] != "pass" and not unclassified and not disagree and patch["generator"] == "gemini"
              and state["attempt"] < s.max_generation_attempts):
            route = "generate"
        else:
            route = "escalate"
        status = "done" if rep["verdict"] == "pass" else "failed"
        note = {"deploy": "cleared for staged rollout", "generate": "retrying with feedback",
                "escalate": "outside autonomy envelope -> human review" if unclassified else "escalating"}[route]
        svc.step(inc, "validate", status, f"Confidence {rep['confidence']:.2f} vs threshold "
                 f"{rep['threshold']:.2f} -> {rep['verdict']}; {note}", confidence=rep["confidence"])
        return {"validation": rep, "route": route}

    def escalate(state: AgentState) -> AgentState:
        inc = state["inc"]
        patch = state.get("patch") or {}
        rep = state.get("validation") or {}
        if inc["fault_class"] == "unclassified":
            reason = "Fault does not match the catalogue; autonomy policy requires human approval."
        elif inc["classification"].get("disagreement"):
            m = inc["classification"]["model"]
            reason = (f"Rule and learned classifiers disagree ({inc['fault_class']} vs {m['fault_class']} "
                      f"at p={m['probability']:.2f}); human review required.")
        elif state.get("deploy_status") == "rolled_back":
            reason = "Canary health gate failed; change was rolled back automatically."
        elif not patch.get("ok"):
            reason = "No repair could be generated."
        else:
            reason = f"Validation confidence {rep.get('confidence', 0):.2f} below threshold {rep.get('threshold', 0):.2f}."
        candidate = bool(patch.get("ok")) and bool(rep.get("gates_ok"))
        inc["escalation"] = {"reason": reason, "candidate_available": candidate, "requested_at": time.time(),
                             "decision": None, "ticket": f"DATA-{inc['id'][4:]}"}
        inc["status"] = "awaiting_approval"
        svc.step(inc, "deploy", "blocked", f"Escalated: {reason}")
        svc.bus.publish("agent.escalation", f"{inc['id']} escalated to on-call: {reason}", level="warn",
                        data={"incident": inc["id"], "candidate": candidate})
        decision = svc.await_decision(inc) if candidate else "reject"
        inc["escalation"]["decision"] = decision
        inc["escalation"]["decided_at"] = time.time()
        if decision == "approve":
            inc["status"] = "approved"
            svc.bus.publish("agent.escalation", f"{inc['id']}: operator approved candidate patch", data={"incident": inc["id"]})
            return {"route": "deploy"}
        inc["status"] = "rejected" if (decision == "reject" and candidate) else "escalated"
        return {"route": "learn"}

    def deploy(state: AgentState) -> AgentState:
        inc, patch = state["inc"], state["patch"]
        v = svc.registry.create(patch["source"], f"agent ({patch['generator']})", patch["summary"], inc["id"])
        inc["version"] = v
        inc["status"] = "deploying"
        svc.step(inc, "deploy", "running", f"v{v} canary rollout {' -> '.join(f'{p}%' for p in s.canary_stages)}")
        svc.canary.start(v, inc["id"])
        svc.bus.publish("deploy.canary", f"v{v} released to {s.canary_stages[0]}% of partitions",
                        data={"version": v, "incident": inc["id"]})
        result = svc.canary.wait(timeout=180)
        inc["canary"] = result
        if not result or result.get("status") != "promoted":
            if result is None or result.get("status") == "running":
                svc.canary.abort()
            svc.step(inc, "deploy", "failed", f"v{v} rolled back: "
                     + (result["history"][-1]["detail"] if result and result.get("history") else "timeout"))
            return {"deploy_status": "rolled_back", "route": "escalate"}
        svc.step(inc, "deploy", "done", f"v{v} promoted to 100% and marked stable")
        return {"deploy_status": "promoted", "route": "learn"}

    def learn(state: AgentState) -> AgentState:
        inc = state["inc"]
        svc.step(inc, "learn", "running", "Recording incident-fix pair and writing report")
        promoted = state.get("deploy_status") == "promoted"
        patch = state.get("patch") or {}
        inc["closed_at"] = time.time()
        if promoted:
            inc["status"] = "resolved"
            inc["resolution"] = "human-approved" if (inc.get("escalation") or {}).get("decision") == "approve"                 else "autonomous"
            inc["mttr_s"] = round(inc["closed_at"] - inc["opened_at"], 2)
        if patch.get("ok"):
            base = svc.registry.source(svc.registry.store.version(inc["version"])["parent"]) if inc.get("version") \
                else svc.registry.source()
            svc.memory.add(incident_id=inc["id"], fault_class=inc["fault_class"], signature=inc.get("signature", ""),
                           diagnosis=inc["diagnosis"]["root_cause"], patch_summary=patch["summary"],
                           base_source=base, patch_source=patch["source"], diff=patch["diff"],
                           outcome="promoted" if promoted else inc["status"], mttr_s=inc.get("mttr_s"),
                           generator=patch["generator"])
        svc.finish(inc)
        svc.step(inc, "learn", "done", ("Stored in memory; " if patch.get("ok") else "") + f"report {inc['id']}.md written")
        return {}

    def route(state: AgentState) -> str:
        return state.get("route", "learn")

    g = StateGraph(AgentState)
    for name, fn in [("detect", detect), ("diagnose", diagnose), ("retrieve", retrieve), ("generate", generate),
                     ("validate", validate), ("escalate", escalate), ("deploy", deploy), ("learn", learn)]:
        g.add_node(name, fn)
    g.set_entry_point("detect")
    g.add_edge("detect", "diagnose")
    g.add_edge("diagnose", "retrieve")
    g.add_edge("retrieve", "generate")
    g.add_conditional_edges("generate", lambda st: "escalate" if st.get("route") == "escalate" else "validate",
                            {"escalate": "escalate", "validate": "validate"})
    g.add_conditional_edges("validate", route, {"deploy": "deploy", "generate": "generate", "escalate": "escalate"})
    g.add_conditional_edges("escalate", route, {"deploy": "deploy", "learn": "learn"})
    g.add_conditional_edges("deploy", route, {"learn": "learn", "escalate": "escalate"})
    g.add_edge("learn", END)
    return g.compile()


GRAPH_SPEC = {
    "nodes": ["detect", "diagnose", "retrieve", "generate", "validate", "escalate", "deploy", "learn"],
    "edges": [["detect", "diagnose"], ["diagnose", "retrieve"], ["retrieve", "generate"],
              ["generate", "validate"], ["validate", "deploy"], ["validate", "generate"],
              ["validate", "escalate"], ["escalate", "deploy"], ["escalate", "learn"],
              ["deploy", "learn"], ["deploy", "escalate"], ["generate", "escalate"]],
}


