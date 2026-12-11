from shpa.agent.deployer import CanaryController
from shpa.pipeline.runner import PartResult
from shpa.pipeline.transforms import V1_SOURCE, VersionRegistry
from shpa.store import Store


def test_canary_promotes_healthy_version():
    reg = VersionRegistry(Store(":memory:"))
    v2 = reg.create(V1_SOURCE, "agent", "Candidate v2", "INC-0001")
    ctrl = CanaryController(reg, stages=(1, 10, 50, 100))
    ctrl.start(v2, "INC-0001")
    assert ctrl.routing() == {"version": v2, "pct": 1}

    events = []
    for bid in range(1, 5):
        evt = ctrl.evaluate({
            "batch_id": bid,
            "_parts": [PartResult(role="canary", version=v2, rows_in=25, ok=True)],
        })
        events.append(evt["event"])

    assert events == ["advanced", "advanced", "advanced", "promoted"]
    assert reg.stable == v2
    assert ctrl.routing() is None


def test_canary_rolls_back_on_regression():
    reg = VersionRegistry(Store(":memory:"))
    v2 = reg.create(V1_SOURCE, "agent", "Regressing v2", "INC-0002")
    ctrl = CanaryController(reg, stages=(1, 10, 50, 100))
    ctrl.start(v2, "INC-0002")

    evt1 = ctrl.evaluate({
        "batch_id": 10,
        "_parts": [PartResult(role="canary", version=v2, rows_in=20, ok=True)],
    })
    assert evt1["event"] == "advanced"

    evt2 = ctrl.evaluate({
        "batch_id": 11,
        "_parts": [
            PartResult(
                role="canary",
                version=v2,
                rows_in=20,
                ok=False,
                error={"type": "ValueError", "message": "bad cast"},
            )
        ],
    })
    assert evt2["event"] == "rolled_back"
    assert reg.stable == 1
    assert reg.store.version(v2)["status"] == "rolled_back"
    assert ctrl.routing() is None
