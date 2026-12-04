from shpa.pipeline import contract
from shpa.pipeline.source import TripFeed
from shpa.pipeline.transforms import V1_SOURCE, compile_transform


def test_clean_batch_passes_upstream_and_staging_contracts():
    batch = TripFeed(rows=120, seed=42).next_batch()
    diff = contract.schema_diff(batch.raw)
    assert not diff["drifted"]

    v1 = compile_transform(V1_SOURCE)
    out = v1(batch.raw.copy(), batch.ctx)
    res = contract.evaluate(out, batch.raw)
    assert contract.passed(res)
    assert contract.failures(res) == []


def test_schema_diff_detects_rename_and_type_change():
    batch = TripFeed(rows=50, seed=3).next_batch()
    renamed = batch.raw.rename(columns={"fare_amount": "fare_amt"})
    diff = contract.schema_diff(renamed)
    assert diff["drifted"]
    assert "fare_amount" in diff["missing"]
    assert any(a["column"] == "fare_amt" for a in diff["added"])

    retyped = batch.raw.copy()
    retyped["trip_distance"] = retyped["trip_distance"].map(lambda v: f"{v:.2f} mi")
    diff2 = contract.schema_diff(retyped)
    assert any(t["column"] == "trip_distance" and t["observed"] == "string" for t in diff2["type_changed"])
