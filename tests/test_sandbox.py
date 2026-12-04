from shpa.agent import sandbox
from shpa.pipeline.source import TripFeed
from shpa.pipeline.transforms import V1_SOURCE


def test_static_policy_blocks_unsafe_code():
    bad_import = "import os\ndef transform(raw, ctx):\n    return raw\n"
    res = sandbox.static_check(bad_import)
    assert not res["ok"]
    assert any("os" in issue for issue in res["issues"])

    bad_eval = "def transform(raw, ctx):\n    eval('1+1')\n    return raw\n"
    res2 = sandbox.static_check(bad_eval)
    assert not res2["ok"]
    assert any("eval" in issue for issue in res2["issues"])

    bad_io = "def transform(raw, ctx):\n    raw.to_csv('leak.csv')\n    return raw\n"
    res3 = sandbox.static_check(bad_io)
    assert not res3["ok"]


def test_sandbox_executes_v1_in_isolated_subprocess():
    batch = TripFeed(rows=60, seed=5).next_batch()
    res = sandbox.run({"stable": V1_SOURCE}, [{"raw": batch.raw, "ctx": batch.ctx}])
    assert res["ok"]
    first = res["results"]["stable"][0]
    assert first["ok"]
    assert len(first["out"]) == len(batch.raw)
