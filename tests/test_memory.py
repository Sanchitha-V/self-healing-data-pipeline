from shpa.agent.memory import IncidentMemory, signature
from shpa.store import Store


def test_tfidf_retrieval_ranks_matching_fault_highest():
    mem = IncidentMemory(Store(":memory:"))
    mem.add(
        incident_id="INC-0001",
        fault_class="schema_rename",
        signature="class_schema_rename exc_KeyError missing_fare_amount added_fare_amt",
        diagnosis="Upstream renamed fare_amount to fare_amt.",
        patch_summary="Map fare_amt -> fare_amount",
        base_source="def transform(raw, ctx): return raw",
        patch_source="def transform(raw, ctx): return raw",
        diff="--- a\n+++ b\n",
        outcome="promoted",
        mttr_s=3.2,
        generator="playbook",
    )
    mem.add(
        incident_id="INC-0002",
        fault_class="null_spike",
        signature="class_null_spike expect_column_values_to_not_be_null_passenger_count",
        diagnosis="Null spike in passenger_count.",
        patch_summary="Impute modal passenger_count",
        base_source="def transform(raw, ctx): return raw",
        patch_source="def transform(raw, ctx): return raw",
        diff="--- a\n+++ b\n",
        outcome="promoted",
        mttr_s=2.9,
        generator="playbook",
    )

    sig = signature(
        {"fault_class": "schema_rename"},
        {"exception": {"type": "KeyError", "message": "'fare_amount'"},
         "schema_diff": {"missing": ["fare_amount"], "added": [{"column": "fare_amt"}], "type_changed": []}},
    )
    hits = mem.search(sig, k=2)
    assert hits
    assert hits[0]["incident_id"] == "INC-0001"
    assert hits[0]["similarity"] > 0.3
