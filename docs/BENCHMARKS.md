# Benchmark Methodology & Results

Every system in the benchmark receives the exact same seeded stream and injected faults. Because `FaultInjector` preserves each batch's uncorrupted original (`batch.clean`), fixes are scored objectively by executing the deployed `stg_trips` version on 3 fresh faulty batches and comparing row-by-row against ground truth.

## Baselines

- **B1**: Rule-based job failure alerting (no repair).
- **B2**: Statistical + IsolationForest anomaly detection (no repair).
- **B3**: LLM-only repair: skips RAG retrieval, shadow validation, and canary gates, deploying directly to 100%.
- **OURS**: Full closed loop (RAG memory + differential shadow validation + canary rollout + human escalation).
- **OURS-NM**: Ablation of `OURS` with incident memory disabled.

## Results Summary

### 1. Synthetic TLC-Schema Feed (7 faults x 3 trials, offline playbook)

| Metric | B1 | B2 | B3 | OURS | OURS-NM |
|---|---:|---:|---:|---:|---:|
| Detection rate (%) | 28.6 | 100.0 | 100.0 | 100.0 | 100.0 |
| Fix success rate (%) | 0.0 | 0.0 | 100.0 | 100.0 | 100.0 |
| False-deployment rate (%) | n/a | n/a | 0.0 | 0.0 | 0.0 |
| Out-of-catalogue fault escalated (%) | n/a | n/a | 0.0 | **100.0** | **100.0** |
| Mean MTTR (s) | n/a | n/a | 0.01 | 3.42 | 2.69 |

### 2. Real NYC TLC January 2024 Replay (7 faults x 3 trials)

| Metric | B1 | B2 | B3 | OURS | OURS-NM |
|---|---:|---:|---:|---:|---:|
| Detection rate (%) | 28.6 | 100.0 | 100.0 | 100.0 | 100.0 |
| Fix success rate (%) | 0.0 | 0.0 | 94.4 | **100.0** | 94.4 |
| False-deployment rate (%) | n/a | n/a | 4.8 | **0.0** | **0.0** |
| Out-of-catalogue fault escalated (%) | n/a | n/a | 0.0 | **100.0** | **100.0** |
| Mean MTTR (s) | n/a | n/a | 0.01 | 3.13 | 4.00 |

### 3. Gemini Patch Generation (`gemini-flash-lite-latest`)

- **B3 (1 trial)**: 100% fix success, 0% unknown fault escalated, mean MTTR `26.06s`.
- **OURS (2 trials)**: 100% fix success, 100% unknown fault escalated. On Trial 2, `OURS` reused 5 patches directly from FAISS memory without calling the LLM, cutting mean MTTR from `25.19s` to `7.99s` (`16.59s` overall mean).
