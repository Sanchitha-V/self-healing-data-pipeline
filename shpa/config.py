"""Runtime configuration, read from environment / .env."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _f(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("SHPA_DATA_DIR", ROOT / "data")))
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-flash-latest"))
    # "auto" = Gemini when a key is present, playbook otherwise; "playbook" forces offline mode
    generator_mode: str = field(default_factory=lambda: os.getenv("SHPA_GENERATOR", "auto"))
    # "synthetic" (seeded generator) or "tlc:<path to a NYC TLC yellow-taxi parquet file>"
    source: str = field(default_factory=lambda: os.getenv("SHPA_SOURCE", "synthetic"))
    # retrieval: "auto" = dense embeddings when the LLM is in use, "dense" = whenever a key exists, "tfidf" = never
    retrieval: str = field(default_factory=lambda: os.getenv("SHPA_RETRIEVAL", "auto"))
    tick_seconds: float = field(default_factory=lambda: _f("SHPA_TICK_SECONDS", 2.5))
    batch_rows: int = field(default_factory=lambda: int(_f("SHPA_BATCH_ROWS", 400)))
    confidence_threshold: float = field(default_factory=lambda: _f("SHPA_CONFIDENCE_THRESHOLD", 0.85))
    canary_stages: tuple[int, ...] = (1, 10, 50, 100)
    warmup_batches: int = 24
    max_generation_attempts: int = 2
    approval_timeout_s: float = 900.0

    @property
    def lake_dir(self) -> Path:
        return self.data_dir / "lake"

    @property
    def reports_dir(self) -> Path:
        return self.data_dir / "reports"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def llm_enabled(self) -> bool:
        if self.generator_mode == "playbook":
            return False
        return bool(self.gemini_api_key)

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.lake_dir / "raw", self.lake_dir / "quarantine",
                  self.reports_dir, self.logs_dir, self.data_dir / "transforms"):
            d.mkdir(parents=True, exist_ok=True)


settings = Settings()


