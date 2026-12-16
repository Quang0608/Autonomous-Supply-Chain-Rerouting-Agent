import json
from collections import Counter
from pathlib import Path

from evaluation.nlp_ingestion.metrics import score


ROOT = Path(__file__).resolve().parents[1] / "evaluation" / "nlp_ingestion"


def _cases(split):
    return [json.loads(line) for line in (ROOT / split / "cases.jsonl").read_text(encoding="utf-8").splitlines()]


def test_dataset_has_planned_sizes_categories_and_leakage_safe_paraphrases():
    development, held_out = _cases("development"), _cases("held_out")
    assert len(development) == 24
    assert len(held_out) == 36
    assert len({c["case_id"] for c in development + held_out}) == 60
    assert Counter(c["category"] for c in development + held_out) == {
        "standard":9,"paraphrase":12,"missing":9,"compound":6,
        "negation":6,"temporal":6,"preference":6,"unsupported":6,
    }
    groups = {}
    for split_name, cases in (("development", development), ("held_out", held_out)):
        for case in cases:
            group = case["paraphrase_group_id"]
            if group:
                groups.setdefault(group, set()).add(split_name)
            assert {"event_types", "missing_or_ambiguous", "preferences", "execution_decision"} <= case["expected"].keys()
    assert len(groups) == 6
    assert all(len(split_names) == 1 for split_names in groups.values())


def test_replay_metrics_separate_provider_and_parse_failures():
    cases = _cases("development")
    predictions = {
        "S01": {"raw_extraction": {"events": [{"type": "PORT_CLOSURE"}]},
                "execution_decision": "READY", "provider_status": "SUCCEEDED", "parse_status": "SUCCEEDED"},
        "S02": {"raw_extraction": {}, "execution_decision": "FAILED",
                "provider_status": "FAILED", "parse_status": "FAILED"},
    }
    report = score(cases, predictions)
    assert report["provider_failures"] == 1
    assert report["parse_failures"] == 1
    assert report["evaluated_denominator"] == 1
    assert report["event_type_accuracy"] == {"correct": 1, "total": 1, "accuracy": 1.0}
    assert report["exact_event_extraction_accuracy"]["total"] == 0
    assert report["raw_field_accuracy"]["total"] == 0
    assert report["canonical_entity_accuracy"]["total"] == 0
