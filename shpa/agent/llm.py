"""Thin Gemini client: JSON or free-text output, embeddings, retries and call accounting."""
from __future__ import annotations

import json
import os
import re
import threading
import time

from ..config import settings


class LLMError(RuntimeError):
    pass


def _extract_json(text: str) -> dict:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            return json.loads(m.group(0))
        raise


class GeminiClient:
    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.api_key = api_key if api_key is not None else settings.gemini_api_key
        self.model = model or settings.gemini_model
        self.embed_model = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001")
        self._client = None
        self._lock = threading.Lock()
        self.calls = 0
        self.failures = 0
        self.embed_calls = 0
        self.total_latency = 0.0
        self.last_error: str | None = None
        self.thinking_budget = int(os.getenv("GEMINI_THINKING_BUDGET", "1024"))
        self.thinking_level = os.getenv("GEMINI_THINKING_LEVEL", "LOW").upper()
        self.timeout_s = float(os.getenv("GEMINI_TIMEOUT_S", "90"))
        self._thinking_ok = True
        self.cooldown_until = 0.0     # set after a quota error: calls fail fast until then

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def _get(self):
        if self._client is None:
            from google import genai
            from google.genai import types
            self._client = genai.Client(api_key=self.api_key,
                                        http_options=types.HttpOptions(timeout=int(self.timeout_s * 1000)))
        return self._client

    def _thinking(self, types):
        if not self._thinking_ok:
            return None
        if "gemini-3" in self.model:
            return types.ThinkingConfig(thinking_level=self.thinking_level)
        if "2.5" in self.model:
            return types.ThinkingConfig(thinking_budget=self.thinking_budget)
        return None

    def _generate(self, system: str, prompt: str, *, temperature: float, max_output_tokens: int, json_mode: bool):
        from google.genai import types

        kw = dict(system_instruction=system, temperature=temperature, max_output_tokens=max_output_tokens)
        if json_mode:
            kw["response_mime_type"] = "application/json"
        think = self._thinking(types)
        if think is not None:
            kw["thinking_config"] = think
        client = self._get()
        try:
            resp = client.models.generate_content(model=self.model, contents=prompt,
                                                  config=types.GenerateContentConfig(**kw))
        except Exception as exc:
            if "thinking" in str(exc).lower() and "thinking_config" in kw:
                self._thinking_ok = False   # model rejects the setting: fall back to its default
                kw.pop("thinking_config")
                resp = client.models.generate_content(model=self.model, contents=prompt,
                                                      config=types.GenerateContentConfig(**kw))
            else:
                raise
        text = resp.text or ""
        finish = str(getattr(resp.candidates[0], "finish_reason", "")) if resp.candidates else ""
        if not text.strip():
            raise LLMError(f"empty response (finish reason: {finish or '?'})")
        if "MAX_TOKENS" in finish:
            raise LLMError("response cut off at the output-token limit")
        return text

    def _call(self, fn, retries: int):
        if time.time() < self.cooldown_until:
            raise LLMError(f"quota cooldown: Gemini paused for {self.cooldown_until - time.time():.0f}s more")
        last: Exception | None = None
        for attempt in range(retries + 1):
            t0 = time.perf_counter()
            try:
                out = fn()
                latency = time.perf_counter() - t0
                with self._lock:
                    self.calls += 1
                    self.total_latency += latency
                    self.last_error = None
                return out, latency
            except Exception as exc:  # network, quota, parse, truncation - retry with backoff
                last = exc
                with self._lock:
                    self.failures += 1
                    self.last_error = f"{type(exc).__name__}: {str(exc)[:200]}"
                if "RESOURCE_EXHAUSTED" in str(exc) or "429" in str(exc)[:40]:
                    # quota: retrying now only wastes the incident's time; pause and let the caller fall back
                    m = re.search(r"retry in ([0-9.]+)s|retryDelay': '([0-9]+)s", str(exc))
                    wait = float(next(g for g in m.groups() if g)) if m else 60.0
                    self.cooldown_until = time.time() + max(30.0, min(wait, 600.0))
                    break
                if attempt < retries:
                    time.sleep(1.5 * (attempt + 1) + (6 if "429" in str(exc) else 0))
        raise LLMError(str(last))

    def generate_json(self, system: str, prompt: str, *, temperature: float = 0.2,
                      max_output_tokens: int = 4096, retries: int = 2) -> tuple[dict, float]:
        if not self.available:
            raise LLMError("GEMINI_API_KEY not configured")
        return self._call(lambda: _extract_json(self._generate(system, prompt, temperature=temperature,
                                                               max_output_tokens=max_output_tokens,
                                                               json_mode=True)), retries)

    def generate_text(self, system: str, prompt: str, *, temperature: float = 0.2, max_output_tokens: int = 16384,
                      retries: int = 2, check=None) -> tuple[str, float]:
        """Free-text generation; `check(text)` may raise ValueError to force a retry (e.g. a missing code block)."""
        if not self.available:
            raise LLMError("GEMINI_API_KEY not configured")

        def once():
            text = self._generate(system, prompt, temperature=temperature, max_output_tokens=max_output_tokens,
                                  json_mode=False)
            if check is not None:
                check(text)
            return text

        return self._call(once, retries)

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not self.available:
            raise LLMError("GEMINI_API_KEY not configured")
        from google.genai import types

        client = self._get()
        resp = client.models.embed_content(model=self.embed_model, contents=texts,
                                           config=types.EmbedContentConfig(task_type="SEMANTIC_SIMILARITY"))
        with self._lock:
            self.embed_calls += 1
        return [list(e.values) for e in resp.embeddings]

    def stats(self) -> dict:
        with self._lock:
            return {"model": self.model, "available": self.available, "calls": self.calls,
                    "failures": self.failures, "embed_calls": self.embed_calls, "embed_model": self.embed_model,
                    "avg_latency_s": round(self.total_latency / self.calls, 2) if self.calls else None,
                    "cooldown_s": max(0, round(self.cooldown_until - time.time())),
                    "last_error": self.last_error}


