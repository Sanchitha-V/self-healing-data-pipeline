# SHPA: Autonomous Self-Healing Data Pipelines via Differential Shadow Validation and Novelty-Gated Fault Recovery

[![CI](https://github.com/Sanchitha-V/self-healing-data-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/Sanchitha-V/self-healing-data-pipeline/actions/workflows/ci.yml) ![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg) [![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**`Python 3.12` · `LangGraph` · `DuckDB` · `scikit-learn (HGB + LOF)` · `FAISS` · `Gemini API` · `FastAPI` · `React` · `TypeScript`**

An autonomous closed-loop recovery engine for streaming and micro-batch data pipelines. SHPA detects upstream schema and distributional faults, synthesizes candidate Python transform patches through retrieval-augmented generation and deterministic playbooks, validates safety against historical known-good batches as a differential oracle inside an AST-restricted subprocess sandbox, and rolls out verified repairs through progressive hash-partitioned canaries with automatic rollback.

Out-of-catalogue faults and patches failing differential equivalence are quarantined and escalated to an operator instead of corrupting downstream warehouse tables.

```mermaid
flowchart TB
    subgraph PIPE["Micro-Batch Data Pipeline (DuckDB)"]
        direction LR
        P1["trips_feed"] --> P2["ingest"]
        P2 --> P3["upstream_contract"]
        P3 --> P4["stg_trips<br/>(versioned, patchable)"]
        P4 --> P5["staging_suite<br/>(11 expectations)"]
        P5 --> P6["fct_trips"]
        P6 --> P7["mart_zone_hourly"]
    end

    subgraph AGENT["LangGraph Recovery State Machine"]
        direction LR
        D["detect<br/>(Rules + HGB + LOF)"] --> G1["diagnose"]
        G1 --> R["retrieve<br/>(FAISS / TF-IDF)"]
        R --> GEN["generate<br/>(Memory / Gemini / Playbook)"]
        GEN -->|"patch ok"| VAL["validate<br/>(AST + python -I oracle)"]
        GEN -->|"no patch"| ESC["escalate<br/>(Human Review)"]
        VAL -->|"retry w/ feedback"| GEN
        VAL -->|"pass >= 0.85"| DEP["deploy<br/>(Canary 1 -> 10 -> 50 -> 100%)"]
        VAL -->|"unknown / fail"| ESC
        DEP -->|"rollback"| ESC
        ESC -->|"approved"| DEP
        ESC -->|"rejected"| LRN["learn<br/>(FAISS + Report)"]
        DEP -->|"promoted"| LRN
    end

    P3 -. "fault / drift signal" .-> D
    P5 -. "contract failure" .-> D
    DEP ==>|"promote patched transform"| P4

    style P4 fill:#0f766e,stroke:#14b8a6,color:#ffffff
    style VAL fill:#1d4ed8,stroke:#60a5fa,color:#ffffff
    style ESC fill:#b45309,stroke:#f59e0b,color:#ffffff
    style DEP fill:#15803d,stroke:#4ade80,color:#ffffff
```

## Problem Statement & Motivation

Conventional data observability platforms (Great Expectations, Deequ, Datadog) stop at alerting on contract violations, while copilot assistants stop at proposing unverified diffs. Neither closes the loop to an automated, production-safe deployment because streaming ETL transforms rarely ship with unit-test oracles covering arbitrary upstream schema drift.

SHPA treats recent known-good micro-batches as a **differential oracle**: a candidate transform patch is promoted only if it repairs the failing batch **and** reproduces row-exact outputs relative to the stable transform across healthy historical batches inside an isolated subprocess sandbox.

## Empirical Benchmark Results

Evaluated across 7 fault classes (`schema_rename`, `type_change`, `null_spike`, `duplicate_keys`, `late_arriving`, `contract_change`, and an out-of-catalogue `unit_change` fault) scored row-by-row against uncorrupted ground truth. Full metrics and per-trial traces live in [`data/bench/`](data/bench/) and [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md).

### Synthetic Feed (7 faults x 3 trials) & Real NYC TLC Jan 2024 Replay

| System | Detection (%) | Fix Success (TLC, %) | False Deploys (TLC, %) | Unknown Fault Escalated (%) |
|---|---:|---:|---:|---:|
| **B1** Rule-based alerting | 28.6 | 0.0 | n/a | n/a |
| **B2** Statistical + IsolationForest detection | 100.0 | 0.0 | n/a | n/a |
| **B3** LLM-only (no validation or canary) | 100.0 | 94.4 | 4.8 | 0.0 |
| **OURS** Full closed loop (Shadow + Canary + RAG) | **100.0** | **100.0** | **0.0** | **100.0** |
| **OURS-NM** Ablation (no incident memory) | 100.0 | 94.4 | 0.0 | 100.0 |

On real NYC TLC trips, bypassing differential shadow validation (`B3`) shipped a broken `contract_change` patch (`4.8%` false-deployment rate) and blindly promoted an out-of-catalogue `unit_change` mutation. With Gemini enabled (`gemini-flash-lite-latest`), retrieving prior repairs from FAISS incident memory reduced mean time to recovery (MTTR) on repeat incidents from **25.2 s** to **8.0 s**.

## Quickstart

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd frontend && npm install && npm run build && cd ..
cp .env.example .env   # optional: add GEMINI_API_KEY (runs offline with playbook fallback if blank)
python run.py --fresh
```

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
cd frontend; npm install; npm run build; cd ..
copy .env.example .env
.\.venv\Scripts\python run.py --fresh
```

Open **http://127.0.0.1:8000** in your browser. Without a Gemini API key, the system executes fully offline using deterministic parameterised repairs while enforcing the exact same AST sandbox, differential shadow validator, and canary rollout gates.

Verify an optional Gemini key:

```bash
python -m shpa.check_llm
```

## Testing, Classifier Training & Benchmarks

```bash
pip install pytest ruff
ruff check shpa tests
pytest -v

# Retrain and evaluate the fault classifier (HistGradientBoosting + LOF novelty guard)
python -m shpa.train_classifier

# Reproduce the 5-system fault-injection benchmark
python -m shpa.bench --trials 3 --generator playbook
```

## Replaying Real NYC TLC Data

Download a monthly *Yellow Taxi Trip Records* Parquet file and *Taxi Zone Lookup Table* CSV from the [NYC TLC open data portal](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page) into `data/tlc/`, then run:

```bash
export SHPA_SOURCE="tlc:data/tlc/yellow_tripdata_2024-01.parquet"
python run.py --fresh
```

## Repository Structure

```text
├── .github/workflows/ci.yml   # Python lint/pytest + TypeScript/Vite build + secret hygiene
├── shpa/
│   ├── agent/                 # detector, HGB+LOF classifier, diagnoser, RAG memory, generator, AST sandbox, shadow validator, canary deployer, LangGraph loop
│   ├── pipeline/              # trip feed, NYC TLC replay, fault injector, 11-rule contracts, versioned transforms, DuckDB runner
│   ├── api.py                 # FastAPI + WebSocket operator console server
│   ├── bench.py               # Reproducible benchmark harness (B1-B3 vs OURS)
│   └── runtime.py             # Continuous micro-batch monitoring loop and incident state machine
├── frontend/                  # React + TypeScript live observability console (Simple & Expert modes)
├── tests/                     # pytest unit and end-to-end recovery suites
├── docs/                      # Architecture mapping, benchmark methodology, and review demo guide
├── scripts/                   # Windows launcher (scripts/windows/) and benchmark/capture utilities
└── data/bench/                # Committed JSON benchmark snapshots
```

## Architectural Trade-offs

- **Swappable local stand-ins:** Kafka -> in-process `EventBus` + JSONL archive; PostgreSQL -> SQLite; Airflow/dbt -> Python DAG runner + DuckDB; Docker/Firecracker -> isolated `python -I` subprocess with AST policy enforcement and stripped builtins. Interfaces are decoupled so production adapters drop in cleanly (see [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)).
- **Quota-resilient LLM fallback:** When Gemini free-tier limits (`429 RESOURCE_EXHAUSTED`) trigger, the generator tracks a cooldown window and seamlessly falls back to parameterised repairs without halting pipeline recovery.

## Authors

Built as B.Tech CSE Capstone Project-I (BCSE497J) at VIT by **Sanchitha V**, **Harshit Arora**, and **Shyam Agarwal**, under the guidance of **Dr. Nalini N**.

Released under the [MIT License](LICENSE).
