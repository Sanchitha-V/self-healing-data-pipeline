# Demo walkthrough (about 10 minutes)

Start clean: `.\.venv\Scripts\python run.py --fresh`, open <http://127.0.0.1:8000>, wait until the topbar says
**pipeline healthy** (warm-up takes about 5 s). Switch the topbar to **Expert** view for the review (Simple view is for day-to-day operators) and keep speed at **1×**.

## 1. The pipeline being monitored: Overview (1 min)

- "This is a live micro-batch pipeline: an upstream trip feed in the NYC TLC schema, staged by `stg_trips`, checked by
  an 11-expectation data contract, loaded into a DuckDB warehouse and a revenue mart."
- Point at the **lineage**, the **batch heartbeat** and the **KPI strip** (availability, MTTR, time to detect).
- "Every batch is scored by three independent detectors: contract checks, robust z-scores with a KS drift test, and an
  IsolationForest over the run telemetry."

## 2. A hard failure: Test faults → *Column rename* (2 min)

- Inject **Column rename**. Switch to **Incidents** straight away.
- Walk the stage rail left to right:
  - **Detect:** KeyError in `stg_trips` plus schema drift, classified as `schema_rename` within ~50 ms of the batch arriving.
  - **Diagnose:** evidence bundle with schema diff, lineage origin (`trips_feed`) and blast radius (fct, mart, dashboard).
  - **Retrieve:** cold start, memory is empty.
  - **Generate:** the patch is a real code diff of `stg_trips`, marked `[auto-heal INC-0001]`.
  - **Validate:** runs in a separate sandboxed process. The differential test proves the fix changes nothing on
    5 known-good historical batches, and confidence must beat 0.85.
  - **Deploy:** canary 1% → 10% → 50% → 100% with a health gate at every stage. Quarantined rows are backfilled afterwards.
  - **Learn:** the incident-fix pair is stored and a report is written. Open **Repair report**.

## 3. A silent failure: *Late-arriving data* (1 min)

- "No exception at all. The old code silently dropped 35% of trips. Row retention collapses, and the contract catches
  what monitoring alone would miss."

## 4. Safety: the agent knows when not to act (2 min)

- Inject **Unannounced unit change** (cents instead of dollars). It is detected through KS drift and a range violation,
  but the class is **unclassified**, so the agent prepares a candidate, validates it, and **escalates** instead of
  deploying. Show the approval banner, then **Approve & deploy**.
- Clear faults. Inject **Canary regression drill** together with **Null spike**: the canary health gate fails at 1%,
  the change is **rolled back automatically**, and the incident escalates. Approve the retry and it goes through.

## 5. Learning: Code versions → *Redeploy original v1* (1 min)

- Click **Redeploy original v1** (simulates a recurrence or a sister pipeline running old code), then inject
  *Column rename* again.
- Retrieval now finds the earlier incident (similarity ≈ 1.0) and the generator **reuses the stored fix** instead of
  calling the LLM (shown as "reused from memory").

## 6. Evidence: Evaluation (1 min)

- "This fills the results table from Review 2 with **measured** numbers: same seeded feed, same injected faults,
  ground-truth scoring, against the three baselines plus a no-memory ablation."
- Point out that B1 misses every silent fault, B2 detects but cannot repair, and B3 deploys the out-of-catalogue fix
  without review. With Gemini enabled, B3 also deploys unvalidated LLM patches.

## 7. What is left: Architecture (1 min)

(Also show **User manual** and flip to **Simple** view once: the same system as a daily operator sees it.)


- Module map M1–M6 with owners, demo stand-ins vs. production components, and the roadmap (RAG with embeddings + vector
  DB, Airflow/dbt + Kafka integration, Great Expectations/TFDV, a learned classifier, fine-tuning as a stretch goal).

## Likely questions

**Is the data real?** The schema is the public NYC TLC trip record format; the values are generated from a seeded model
so that every injected fault has exact ground truth. Swapping in real TLC parquet files is a loader change.

**Isn't the playbook just hard-coding the answers?** It is the offline fallback, and its templates are parameterised by
the evidence (for example, the rename mapping is inferred by name similarity plus type compatibility). The primary path
is Gemini, which writes the patch from the evidence and retrieved fixes. Either way the output is only a *candidate*:
it must pass the same sandbox and validation gate.

**How do you validate without a test suite?** Differential testing on history: the candidate must reproduce the stable
version's output exactly on recent known-good batches, *and* make the incident batch pass the full contract.

**What stops a bad patch reaching production?** The static policy check, the sandbox, the confidence gate, the canary
health gate at every stage, automatic rollback, quarantine (bad partitions never load), and human escalation for
anything outside the catalogue.

**Why does B3 look as good as OURS in playbook mode, and faster?** Offline, B3 uses the same deterministic templates,
so its patches are right by construction; it is faster only because it skips validation and the canary. The difference
is safety: B3 deploys the out-of-catalogue unit-change fix with no review (0% escalated vs 100%). With Gemini, B3 also
ships unvalidated LLM patches, which is where the false-deployment rate separates.

**Memory doesn't change MTTR in the table. Why keep it?** In playbook mode generation is instant, so reuse saves nothing.
With Gemini, an exact recurrence skips the LLM call entirely (seconds saved per incident), and similar incidents are fed
to the LLM as worked examples. That is the RAG work planned for Project II.

**Why one agent, not a multi-agent framework?** The loop is sequential with conditional branches, which is exactly a
LangGraph state machine. Review 2 scoped CrewAI/AutoGen out deliberately.


