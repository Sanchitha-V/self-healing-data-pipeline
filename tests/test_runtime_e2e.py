import time

from shpa.config import Settings
from shpa.runtime import Runtime


def test_headless_runtime_resolves_schema_rename():
    s = Settings()
    s.warmup_batches = 12
    s.tick_seconds = 0.05
    rt = Runtime(s, headless=True, persist=False, use_llm=False, seed=77)
    try:
        rt._warmup()
        rt.inject("schema_rename")
        deadline = time.time() + 25.0
        while time.time() < deadline:
            rt.tick(quiet=True)
            if rt.last_incident and rt.active is None:
                break
            time.sleep(0.05)

        inc = rt.last_incident
        assert inc is not None, "incident did not open and resolve within timeout"
        assert inc["fault_class"] == "schema_rename"
        assert inc["status"] == "resolved"
        assert inc["resolution"] == "autonomous"
        assert rt.registry.stable >= 2
    finally:
        rt.stop()
