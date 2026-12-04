from shpa.agent.generator import playbook
from shpa.agent.validator import ShadowValidator
from shpa.pipeline.faults import FaultInjector
from shpa.pipeline.source import TripFeed
from shpa.pipeline.transforms import V1_SOURCE


def test_shadow_validator_passes_valid_playbook_patch():
    feed = TripFeed(rows=100, seed=13)
    history = []
    for _ in range(5):
        b = feed.next_batch()
        history.append({"raw": b.raw, "ctx": b.ctx})

    inj = FaultInjector(seed=14)
    inj.activate("schema_rename")
    bad_batch = inj.apply(feed.next_batch())

    patched_src, _ = playbook(
        "schema_rename",
        "INC-TEST",
        {},
        {"renames": [{"expected": "fare_amount", "observed": "fare_amt"}]},
        V1_SOURCE,
    )
    val = ShadowValidator(threshold=0.85).validate(
        patched_src, V1_SOURCE, {"raw": bad_batch.raw, "ctx": bad_batch.ctx}, history
    )
    assert val["gates_ok"]
    assert val["confidence"] >= 0.85
    assert val["verdict"] == "pass"
