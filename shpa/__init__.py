"""Self-Healing Pipeline Agent (SHPA).

Package layout mirrors the module split from Review 2:
  M1 ingestion & telemetry   -> shpa.pipeline.*, shpa.agent.monitor
  M2 detection & classify    -> shpa.agent.detector
  M3 diagnosis & retrieval   -> shpa.agent.diagnoser, shpa.agent.memory
  M4 repair generation       -> shpa.agent.generator, shpa.agent.llm
  M5 shadow validation       -> shpa.agent.sandbox, shpa.agent.validator
  M6 deployment & memory     -> shpa.agent.deployer, shpa.agent.reporter
The agent loop that ties them together lives in shpa.agent.graph (LangGraph).
"""

__version__ = "0.3.0"


