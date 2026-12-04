from shpa.agent.detector import Detector
from shpa.pipeline.faults import FaultInjector
from shpa.pipeline.runner import PipelineRunner, Warehouse
from shpa.pipeline.source import TripFeed
from shpa.pipeline.transforms import VersionRegistry
from shpa.store import Store


def _warmed_components(seed: int = 11):
    feed = TripFeed(rows=250, seed=seed)
    runner = PipelineRunner(VersionRegistry(Store(":memory:")), Warehouse(), None)
    det = Detector(min_history=10)
    for _ in range(14):
        run = runner.run(feed.next_batch())
        det.observe(run)
        det.learn(run)
    return feed, runner, det


def test_detector_classifies_catalogued_faults():
    feed, runner, det = _warmed_components()
    inj = FaultInjector(seed=9)

    for fault in ("schema_rename", "type_change", "null_spike", "duplicate_keys", "late_arriving", "contract_change"):
        inj.clear()
        inj.activate(fault)
        run = runner.run(inj.apply(feed.next_batch()))
        obs = det.observe(run)
        assert obs["anomalous"], f"{fault} was not flagged as anomalous"
        assert obs["classification"]["fault_class"] == fault


def test_unit_change_is_flagged_as_unclassified():
    feed, runner, det = _warmed_components(seed=21)
    inj = FaultInjector(seed=22)
    inj.activate("unit_change")
    run = runner.run(inj.apply(feed.next_batch()))
    obs = det.observe(run)
    assert obs["anomalous"]
    assert obs["classification"]["fault_class"] == "unclassified"
