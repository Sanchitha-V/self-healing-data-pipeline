# Architecture & Module Map

SHPA is organized into six modules orchestrated by a single LangGraph state machine (`shpa/agent/graph.py`).

## Module Breakdown

| Module | Responsibility | Implementation |
|---|---|---|
| **M1: Ingestion & Telemetry** | Micro-batch feed, raw lake archiving, event bus | `shpa/pipeline/source.py`, `tlc.py`, `runner.py`, `events.py` |
| **M2: Detection & Classification** | 11-expectation contract, robust z-scores, KS drift, IsolationForest + HistGradientBoosting classifier with LOF novelty guard | `shpa/pipeline/contract.py`, `shpa/agent/detector.py`, `learned.py` |
| **M3: Diagnosis & Retrieval** | Evidence bundle (schema diff, lineage, blast radius) + RAG memory (Gemini embeddings + FAISS, TF-IDF fallback) | `shpa/agent/diagnoser.py`, `shpa/agent/memory.py` |
| **M4: Repair Generation** | Memory reuse on exact recurrence, Gemini patch generation with validator feedback retries, parameterised playbook fallback | `shpa/agent/generator.py`, `shpa/agent/llm.py` |
| **M5: Shadow Validation** | AST policy check, isolated `python -I` subprocess, differential testing vs. stable on known-good history, confidence gate (`>= 0.85`) | `shpa/agent/sandbox.py`, `sandbox_worker.py`, `validator.py` |
| **M6: Deployment & Reporting** | Hash-partitioned canary (`1% -> 10% -> 50% -> 100%`), automatic rollback, quarantine backfill, Markdown incident reports | `shpa/agent/deployer.py`, `reporter.py`, `frontend/` |

## Production Stand-in Mapping

| Production Component | Local Implementation | Portability Notes |
|---|---|---|
| Apache Kafka + Filebeat | In-process `EventBus` + JSONL log | Same publish/subscribe contract |
| PostgreSQL | SQLite (`shpa/store.py`) | Standard SQL tables |
| Airflow + dbt | Python DAG runner + DuckDB | Stages map 1:1 to tasks/models |
| Great Expectations | Expectation suite in GE vocabulary | Same rule names & thresholds |
| Pinecone / Managed Vector DB | FAISS (`IndexFlatIP`) + TF-IDF fallback | Cosine similarity over normalized embeddings |
| Docker / Firecracker | `python -I` subprocess + AST check | Same `run(variants, inputs)` interface |
| Argo Rollouts | Hash-partition `CanaryController` | Same progressive health gates & rollback |
