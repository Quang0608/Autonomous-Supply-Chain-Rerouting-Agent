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
            assert {"events", "canonical_events", "event_types", "missing_or_ambiguous", "preferences",
                    "missing_fields", "unsupported_conditions", "field_knowledge", "known_facts",
                    "unknown_facts", "inapplicable_fields", "raw_extraction", "normalized_interpretation",
                    "execution_decision"} <= case["expected"].keys()
    assert len(groups) == 6
    assert all(len(split_names) == 1 for split_names in groups.values())
    canonical=json.loads((ROOT.parents[1]/"data/builds/research_1500/services.json").read_text(encoding="utf-8"))
    service_ids={row["service_id"] for row in canonical}
    ports=json.loads((ROOT.parents[1]/"data/builds/research_1500/ports.json").read_text(encoding="utf-8"))
    port_ids={row["port_id"] for row in ports}
    for case in development+held_out:
        expected=case["expected"]
        assert expected["raw_extraction"]["events"]==expected["events"]
        assert expected["normalized_interpretation"]["events"]==expected["canonical_events"]
        for event in expected["canonical_events"]:
            if event.get("target_service_id"):
                assert event["target_service_id"] in service_ids
            if event.get("target_port_id"):
                assert event["target_port_id"] in port_ids
        if expected["execution_decision"]=="READY":
            assert expected["canonical_events"]
            for event in expected["canonical_events"]:
                required=("target_port_id","start_time","end_time","affected_operations") if event["type"]=="PORT_CLOSURE" else ("target_service_id","start_time","end_time","semantics")
                assert all(key in event for key in required)
                if event["type"]=="SERVICE_DELAY": assert "delay_hours" in event
    r02=next(c for c in development+held_out if c["case_id"]=="R02")
    assert r02["expected"]["execution_decision"]=="READY"
    m06=next(c for c in development+held_out if c["case_id"]=="M06")
    assert "target_service_id" not in m06["expected"]["canonical_events"][0]
    for case_id in ("M08","T06"):
        ambiguous=next(c for c in development+held_out if c["case_id"]==case_id)
        assert "delay_hours" not in ambiguous["expected"]["events"][0]
        assert "delay_hours" not in ambiguous["expected"]["canonical_events"][0]


def test_replay_metrics_separate_provider_and_parse_failures():
    cases = _cases("development")
    predictions = {
        "S01": {"raw_extraction": {"events": [{"type": "PORT_CLOSURE"}]},
                "execution_decision": "READY", "provider_status": "SUCCEEDED", "parse_status": "SUCCEEDED"},
        "S02": {"raw_extraction": {}, "execution_decision": "FAILED",
                "provider_status": "SUCCEEDED", "parse_status": "FAILED"},
        "S03": {"raw_extraction": {}, "execution_decision": "FAILED",
                "provider_status": "FAILED", "parse_status": "FAILED"},
    }
    report = score(cases, predictions)
    assert report["provider_failures"] == 1
    assert report["parse_failures"] == 1
    assert report["successfully_parsed_denominator"] == 1
    assert report["conditional_event_set_accuracy"] == {"correct": 0, "total": 1, "accuracy": 0.0}
    assert report["conditional_field_accuracy"]["total"] > 0
    assert report["conditional_canonical_entity_accuracy"]["total"] > 0
    assert report["missing_predictions"]==21
    assert report["overall_task_success_rate"]["total"]==24
    category=report["per_category"]["standard"]
    assert category["cases"]==4 and category["evaluated"]==1
    assert category["event_set_accuracy"]["total"]==1
    assert "unsupported_condition_handling" in category
    assert "token_usage" in category and "latency_seconds" in category


def test_metrics_match_compound_events_order_independently_and_normalize_fields():
    case={"case_id":"X1","category":"compound","expected":{
        "events":[{"type":"PORT_CLOSURE","target_port_text":"Singapore","start_time":"2027-01-01T00:00:00Z",
                    "end_time":"2027-01-02T00:00:00Z","affected_operations":["ARRIVAL","DEPARTURE"]},
                   {"type":"SERVICE_DELAY","target_service_text":"SVC-X","start_time":"2027-01-03T00:00:00Z",
                    "end_time":"2027-01-04T00:00:00Z","semantics":"DEPARTURE_WINDOW","delay_hours":1.5}],
        "canonical_events":[{"type":"PORT_CLOSURE","target_port_id":"SGSIN","start_time":"2027-01-01T00:00:00Z",
                              "end_time":"2027-01-02T00:00:00Z","affected_operations":["ARRIVAL","DEPARTURE"]},
                             {"type":"SERVICE_DELAY","target_service_id":"SVC-X","start_time":"2027-01-03T00:00:00Z",
                              "end_time":"2027-01-04T00:00:00Z","semantics":"DEPARTURE_WINDOW","delay_hours":1.5}],
        "preferences":{},"missing_fields":[],"unsupported_conditions":[],"execution_decision":"READY"}}
    prediction={"raw_extraction":{"events":[{"type":"SERVICE_DELAY","target_service_text":"SVC-X","start_time":"2027-01-03T00:00:00+00:00",
                    "end_time":"2027-01-04T00:00:00Z","semantics":"DEPARTURE_WINDOW","delay_hours":"90 minutes"},
                    {"type":"PORT_CLOSURE","target_port_text":"Singapore","start_time":"2027-01-01T00:00:00Z",
                     "end_time":"2027-01-02T00:00:00Z","affected_operations":["DEPARTURE","ARRIVAL"]}]},
                "normalized_interpretation":{"events":[{"type":"SERVICE_DELAY","target_service_id":"SVC-X","start_time":"2027-01-03T00:00:00Z",
                    "end_time":"2027-01-04T00:00:00Z","semantics":"DEPARTURE_WINDOW","delay_hours":1.5},
                    {"type":"PORT_CLOSURE","target_port_id":"SGSIN","start_time":"2027-01-01T00:00:00Z",
                     "end_time":"2027-01-02T00:00:00Z","affected_operations":["DEPARTURE","ARRIVAL"]}]},
                "execution_decision":"READY","provider_status":"SUCCEEDED","parse_status":"SUCCEEDED"}
    report=score([case],{"X1":prediction})
    assert report["conditional_event_set_accuracy"]=={"correct":1,"total":1,"accuracy":1.0}
    assert report["conditional_normalized_interpretation_accuracy"]["accuracy"]==1.0


def test_false_acceptance_detects_wrong_entity_and_missing_prediction_is_not_success():
    case={"case_id":"X2","category":"standard","expected":{
        "events":[{"type":"SERVICE_SUSPENSION","target_service_text":"SVC-X","start_time":"2027-01-01T00:00:00Z",
                    "end_time":"2027-01-02T00:00:00Z","semantics":"DEPARTURE_WINDOW"}],
        "canonical_events":[{"type":"SERVICE_SUSPENSION","target_service_id":"SVC-X","start_time":"2027-01-01T00:00:00Z",
                              "end_time":"2027-01-02T00:00:00Z","semantics":"DEPARTURE_WINDOW"}],
        "preferences":{},"missing_fields":[],"unsupported_conditions":[],"execution_decision":"READY"}}
    prediction={"raw_extraction":{"events":case["expected"]["events"]},
                "normalized_interpretation":{"events":[{**case["expected"]["canonical_events"][0],"target_service_id":"SVC-WRONG"}]},
                "execution_decision":"READY","provider_status":"SUCCEEDED","parse_status":"SUCCEEDED"}
    report=score([case],{"X2":prediction})
    assert report["false_acceptance_rate"]=={"correct":1,"total":1,"accuracy":1.0}
    assert report["conditional_canonical_entity_accuracy"]["correct"]==0
    missing=score([case],{})
    assert missing["missing_predictions"]==1
    assert missing["overall_task_success_rate"]=={"correct":0,"total":1,"accuracy":0.0}
    assert missing["false_rejection_rate"]=={"correct":0,"total":0,"accuracy":None}


def test_paraphrase_consistency_compares_operation_scope_not_only_event_type():
    event={"type":"PORT_CLOSURE","target_port_id":"SGSIN","start_time":"2027-01-01T00:00:00Z",
           "end_time":"2027-01-02T00:00:00Z","affected_operations":["DEPARTURE"]}
    cases=[{"case_id":key,"category":"paraphrase","paraphrase_group_id":"PG",
            "expected":{"events":[],"canonical_events":[event],"preferences":{},"missing_fields":[],
                        "unsupported_conditions":[],"execution_decision":"READY"}} for key in ("A","B")]
    predictions={key:{"raw_extraction":{"events":[]},"normalized_interpretation":{"events":[
                    {**event,"affected_operations":operations}]},"execution_decision":"READY",
                    "provider_status":"SUCCEEDED","parse_status":"SUCCEEDED"}
                 for key,operations in (("A",["DEPARTURE"]),("B",["ARRIVAL"]))}
    report=score(cases,predictions)
    assert report["paraphrase_consistency"]=={"correct":0,"total":1,"accuracy":0.0}


def test_captured_output_replays_through_real_ingestion_and_scores_offline(tmp_path):
    from evaluation.nlp_ingestion.evaluation_runner import replay
    case=next(c for c in _cases("development") if c["case_id"]=="S01")
    raw={"events":[{"type":"PORT_CLOSURE","target_port_text":"Port Singapore",
        "start_time":"2027-01-04T00:00:00Z","end_time":"2027-01-05T00:00:00Z",
        "affected_operations":["ARRIVAL"],"evidence":[
            {"field_name":"type","source_text":"is closed"},
            {"field_name":"target_port_text","source_text":"Port Singapore"},
            {"field_name":"start_time","source_text":"2027-01-04T00:00Z"},
            {"field_name":"end_time","source_text":"2027-01-05T00:00Z"},
            {"field_name":"affected_operations","source_text":"closed to arrivals"}]}],
        "extracted_preferences":{},"preference_evidence":[],"unresolved_fields":[],
        "unsupported_conditions":[],"clarification_questions":[]}
    capture_rows=[{"case_id":"S01","notice":case["notice"],"preferences":{},
              "raw_extraction":raw,"provider_status":"SUCCEEDED","parse_status":"SUCCEEDED",
              "prompt_name":prompt} for prompt in ("original","revised")]
    input_file=tmp_path/"synthetic-capture.jsonl"
    output_file=tmp_path/"synthetic-replay.jsonl"
    try:
        input_file.write_text("".join(json.dumps(row)+"\n" for row in capture_rows),encoding="utf-8")
        replay(input_file,output_file)
        rows=[json.loads(line) for line in output_file.read_text(encoding="utf-8").splitlines()]
    finally:
        input_file.unlink(missing_ok=True)
        output_file.unlink(missing_ok=True)
    assert {row["configuration"] for row in rows}=={"A","B","C","D"}
    prediction=next(row for row in rows if row["configuration"]=="D")
    report=score([case],{"S01":prediction})
    assert prediction["execution_decision"]=="READY"
    assert report["conditional_event_set_accuracy"]["accuracy"]==1.0
    assert report["conditional_normalized_interpretation_accuracy"]["accuracy"]==1.0, json.dumps({
        "normalized_events":prediction["normalized_interpretation"]["events"],
        "expected":case["expected"]["canonical_events"],"metrics":report["case_rows"][0]},indent=2)
    assert report["overall_task_success_rate"]["accuracy"]==1.0
    baseline=next(row for row in rows if row["configuration"]=="A")
    assert baseline["validator_revision"]
    assert baseline["parse_status"]=="SUCCEEDED"
