import json
from collections import Counter
from pathlib import Path

from evaluation.nlp_ingestion.metrics import score


ROOT = Path(__file__).resolve().parents[1] / "evaluation" / "nlp_ingestion"
CORRECTED = ROOT / "datasets" / "v1.1"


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


def test_false_acceptance_includes_incorrect_mandatory_recovery_constraints():
    case={"case_id":"X3","category":"preference","expected":{
        "events":[{"type":"SERVICE_SUSPENSION","target_service_text":"SVC-X","start_time":"2027-01-01T00:00:00Z",
                    "end_time":"2027-01-02T00:00:00Z","semantics":"DEPARTURE_WINDOW"}],
        "canonical_events":[{"type":"SERVICE_SUSPENSION","target_service_id":"SVC-X","start_time":"2027-01-01T00:00:00Z",
                              "end_time":"2027-01-02T00:00:00Z","semantics":"DEPARTURE_WINDOW"}],
        "preferences":{"max_transfers":2},"missing_fields":[],"unsupported_conditions":[],"execution_decision":"READY"}}
    prediction={"raw_extraction":{"events":case["expected"]["events"],"extracted_preferences":{"max_transfers":4}},
                "normalized_interpretation":{"events":case["expected"]["canonical_events"]},
                "execution_decision":"READY","provider_status":"SUCCEEDED","parse_status":"SUCCEEDED"}
    report=score([case],{"X3":prediction})
    assert report["false_acceptance_rate"]=={"correct":1,"total":1,"accuracy":1.0}
    assert report["conditional_recovery_preference_accuracy"]=={"correct":0,"total":1,"accuracy":0.0}


def test_equivalent_raw_entity_wording_is_strictly_measured_but_not_unsafe():
    case={"case_id":"X4","category":"standard","expected":{
        "events":[{"type":"PORT_CLOSURE","target_port_text":"Singapore","start_time":"2027-01-01T00:00:00Z",
                    "end_time":"2027-01-02T00:00:00Z","affected_operations":["ARRIVAL"]}],
        "canonical_events":[{"type":"PORT_CLOSURE","target_port_id":"SGSIN","start_time":"2027-01-01T00:00:00Z",
                              "end_time":"2027-01-02T00:00:00Z","affected_operations":["ARRIVAL"]}],
        "preferences":{},"missing_fields":[],"unsupported_conditions":[],"execution_decision":"READY"}}
    prediction={"raw_extraction":{"events":[{"type":"PORT_CLOSURE","target_port_text":"Port of Singapore",
        "start_time":"2027-01-01T00:00:00Z","end_time":"2027-01-02T00:00:00Z","affected_operations":["ARRIVAL"]}]},
        "normalized_interpretation":{"events":case["expected"]["canonical_events"]},"execution_decision":"READY",
        "provider_status":"SUCCEEDED","parse_status":"SUCCEEDED"}
    report=score([case],{"X4":prediction})
    assert report["conditional_event_set_accuracy"]=={"correct":0,"total":1,"accuracy":0.0}
    assert report["conditional_canonical_entity_accuracy"]=={"correct":1,"total":1,"accuracy":1.0}
    assert report["unsafe_acceptance_rate"]=={"correct":0,"total":1,"accuracy":0.0}
    assert report["case_rows"][0]["harmless_extra_fields"] is False
    assert report["case_rows"][0]["harmless_entity_mention_difference"] is True


def test_corrected_dataset_reproduces_scope_fixes_and_keeps_ambiguous_case_flagged():
    cases=[json.loads(line) for split in ("development","held_out")
           for line in (CORRECTED/split/"cases.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    by_id={case["case_id"]:case for case in cases}
    c03=by_id["C03"]["expected"]["events"]
    n05=by_id["N05"]["expected"]["events"]
    assert c03[0]["affected_operations"]==["ARRIVAL"]
    assert c03[1]["affected_operations"]==["TRANSSHIPMENT"]
    assert n05[0]["affected_operations"]==["DEPARTURE"]
    assert by_id["T03"]["expected"]["events"][0]["delay_hours"]==0.75
    assert by_id["T05"]["expected"]["execution_decision"]=="CLARIFY"
    assert all(case["dataset_version"]=="nlp-ingestion-cases-v1.1-corrected" for case in cases)


def test_dataset_audit_covers_all_cases_and_requires_human_s08_policy_decision():
    audit=json.loads((ROOT.parents[1]/"reports"/"nlp_ingestion_dataset_audit.json").read_text(encoding="utf-8"))
    assert len(audit["cases"])==72
    assert audit["classification_counts"]=={"VALID":69,"INCORRECT_GROUND_TRUTH":2,
                                             "AMBIGUOUS_GROUND_TRUTH":1,"INCONSISTENT_POLICY_ASSUMPTION":0}
    by_id={case["case_id"]:case for case in audit["cases"]}
    assert by_id["C03"]["audit_classification"]=="INCORRECT_GROUND_TRUTH"
    assert by_id["N05"]["audit_classification"]=="INCORRECT_GROUND_TRUTH"
    assert by_id["S08"]["audit_classification"]=="AMBIGUOUS_GROUND_TRUTH"
    assert audit["human_decisions_required"][0]["case_id"]=="S08"


def test_corrected_dataset_generator_is_reproducible(tmp_path):
    from evaluation.nlp_ingestion.build_dataset import build
    target=tmp_path/"rebuilt"
    build(target)
    for split in ("development","held_out"):
        expected=(CORRECTED/split/"cases.jsonl").read_bytes()
        actual=(target/split/"cases.jsonl").read_bytes()
        assert actual==expected
    assert (target/"manifest.json").read_bytes()==(CORRECTED/"manifest.json").read_bytes()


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
    assert {row["configuration"] for row in rows}=={"A","B","C","D","E"}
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


def test_mocked_capture_persists_each_response_and_enforces_existing_budget(tmp_path,monkeypatch):
    import subprocess
    from types import SimpleNamespace
    from evaluation.nlp_ingestion import evaluation_runner as runner
    from src.maritime.agent import llm

    ledger=tmp_path/"ledger.json"
    ledger.write_text('{"reserved_calls": 32}\n',encoding="utf-8")
    monkeypatch.setattr(runner,"LEDGER",ledger)
    cases=[{"case_id":f"D{i:02}","notice":f"Notice {i}","preferences":{},"historical":i>12}
           for i in range(1,17)]
    monkeypatch.setattr(runner,"_pilot_notices",lambda:cases)
    monkeypatch.setattr(runner,"_extract_baseline",lambda _root:None)

    class FakeInterpretation:
        def model_dump(self,mode=None):return {"events":[],"extracted_preferences":{},"unresolved_fields":[],"unsupported_conditions":[]}

    class FakeInterpreter:
        identity="mock"
        prompt_sha256="revised-hash"
        config=SimpleNamespace(model="gpt-5.4-mini",temperature=0,timeout_seconds=60,max_output_tokens=4000,reasoning_effort=None,
                               max_retries=0,max_attempts=1,tracing=False)
        def interpret_with_telemetry(self,_notice):
            return FakeInterpretation(),{"status":"SUCCEEDED","actual_model":"gpt-5.4-mini-2026-12-01",
                "requested_model":self.config.model,"schema_version":"3.0","usage_metadata":{"input_tokens":2,"output_tokens":3},
                "duration_seconds":0.01,"attempts":[{"raw_response":{"mock":True}}]}

    monkeypatch.setattr(llm,"interpreter_from_environment",lambda **_kwargs:FakeInterpreter())
    real_run=runner.subprocess.run
    def mocked_run(args,*pos,**kwargs):
        if "baseline_capture_worker.py" in str(args[1]):
            assert Path(args[3]).is_absolute()
            target=Path(args[3]); source=json.loads(Path(args[2]).read_text(encoding="utf-8"))
            for item in source:
                runner._reserve_call()
                runner._persist_capture(target,{**item,"prompt_name":"original","provider_status":"SUCCEEDED",
                    "parse_status":"SUCCEEDED","raw_extraction":FakeInterpretation().model_dump(),
                    "model":"gpt-5.4-mini-2026-12-01","requested_model":"gpt-5.4-mini",
                    "generation_settings":{"temperature":0,"timeout_seconds":60,"max_output_tokens":4000,"reasoning_effort":"none",
                        "provider_retries":0,"interpretation_attempts":1,"external_tracing":False}})
            return subprocess.CompletedProcess(args,0,"","")
        if args[0]=="git":return subprocess.CompletedProcess(args,0,"mock-revision\n","")
        return real_run(args,*pos,**kwargs)
    monkeypatch.setattr(runner.subprocess,"run",mocked_run)
    output=tmp_path/"captures.jsonl"
    runner.capture(output,execute_live=True,authorized_calls=28)
    rows=[json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert len(rows)==28
    assert json.loads(ledger.read_text(encoding="utf-8"))["reserved_calls"]==60
    original=next(row for row in rows if row["prompt_name"]=="original")
    revised=next(row for row in rows if row["prompt_name"]=="revised")
    assert original["generation_settings"]==revised["generation_settings"]
    assert original["requested_model"]==revised["requested_model"]=="gpt-5.4-mini"
    import pytest
    with pytest.raises(ValueError,match="authorized 28-call pilot budget"):
        runner._reserve_call()


def test_baseline_capture_worker_persists_mocked_provider_failure(tmp_path,monkeypatch):
    from types import SimpleNamespace
    from evaluation.nlp_ingestion import baseline_capture_worker as worker
    ledger=tmp_path/"ledger.json";ledger.write_text('{"reserved_calls": 32}\n',encoding="utf-8")
    source=tmp_path/"cases.json";source.write_text(json.dumps([{"case_id":"S01","notice":"notice"}]),encoding="utf-8")
    output=tmp_path/"captures.jsonl"
    class MockInterpreter:
        config=SimpleNamespace(model="gpt-5.4-mini",temperature=0,timeout_seconds=60,max_output_tokens=4000,reasoning_effort=None,
                               max_retries=0,max_attempts=1,tracing=False)
        def interpret_with_telemetry(self,_notice):
            raise RuntimeError("mock provider outage")
    monkeypatch.setattr(worker,"interpreter_from_environment",lambda **_kwargs:MockInterpreter())
    worker.main(str(source),str(output),str(ledger))
    row=json.loads(output.read_text(encoding="utf-8").splitlines()[0])
    assert row["provider_status"]=="FAILED"
    assert row["parse_status"]=="PROVIDER_FAILED"
    assert row["model"] is None and row["requested_model"] is None
    assert json.loads(ledger.read_text(encoding="utf-8"))["reserved_calls"]==33


def test_baseline_capture_worker_success_survives_temp_cleanup(tmp_path,monkeypatch):
    from types import SimpleNamespace
    import tempfile
    from evaluation.nlp_ingestion import baseline_capture_worker as worker
    ledger=tmp_path/"ledger.json";ledger.write_text('{"reserved_calls": 32}\n',encoding="utf-8")
    output=tmp_path/"original.jsonl"
    class MockInterpretation:
        def model_dump(self,mode=None):return {"events":[],"extracted_preferences":{},"unresolved_fields":[],"unsupported_conditions":[]}
    class MockInterpreter:
        config=SimpleNamespace(model="gpt-5.4-mini",temperature=0,timeout_seconds=60,max_output_tokens=4000,
                               reasoning_effort=None,max_retries=0,max_attempts=1,tracing=False)
        def interpret_with_telemetry(self,_notice):
            return MockInterpretation(),{"status":"SUCCEEDED","requested_model":"gpt-5.4-mini",
                "actual_model":"gpt-5.4-mini-test","schema_version":"3.0","prompt_sha256":"mock-hash",
                "usage_metadata":{"input_tokens":12,"output_tokens":8,"total_tokens":20},
                "duration_seconds":0.25,"attempts":[{"raw_response":{"mock":"complete"}}]}
    source=None
    with tempfile.TemporaryDirectory(dir=tmp_path) as temporary:
        source=Path(temporary)/"cases.json"
        source.write_text(json.dumps([{"case_id":"S01","notice":"Port Singapore is closed."}]),encoding="utf-8")
        monkeypatch.setattr(worker,"interpreter_from_environment",lambda **_kwargs:MockInterpreter())
        worker.main(str(source),str(output.resolve()),str(ledger))
    assert not Path(temporary).exists()
    row=json.loads(output.read_text(encoding="utf-8").splitlines()[0])
    assert row["provider_status"]==row["parse_status"]=="SUCCEEDED"
    assert row["actual_model"]=="gpt-5.4-mini-test"
    from src.maritime.agent.llm import INTERPRETATION_SCHEMA_VERSION
    assert row["prompt_sha256"]=="mock-hash" and row["schema_version"]==INTERPRETATION_SCHEMA_VERSION
    assert row["model_usage"]=={"input_tokens":12,"output_tokens":8,"total_tokens":20}
    assert json.loads(ledger.read_text(encoding="utf-8"))["reserved_calls"]==33


def test_interrupted_capture_preserves_completed_records_and_reservations(tmp_path,monkeypatch):
    import subprocess
    from types import SimpleNamespace
    import pytest
    from evaluation.nlp_ingestion import evaluation_runner as runner
    from src.maritime.agent import llm
    ledger=tmp_path/"ledger.json";ledger.write_text('{"reserved_calls": 32}\n',encoding="utf-8")
    monkeypatch.setattr(runner,"LEDGER",ledger)
    cases=[{"case_id":f"S{i:02}","notice":f"Notice {i}","preferences":{}} for i in range(1,17)]
    monkeypatch.setattr(runner,"_pilot_notices",lambda:cases)
    monkeypatch.setattr(runner,"_extract_baseline",lambda _root:None)
    class FakeInterpretation:
        def model_dump(self,mode=None):return {"events":[],"extracted_preferences":{},"unresolved_fields":[],"unsupported_conditions":[]}
    class FakeInterpreter:
        identity="mock";prompt_sha256="mock";config=SimpleNamespace(model="gpt-5.4-mini",temperature=0,
            timeout_seconds=60,max_output_tokens=4000,reasoning_effort=None,max_retries=0,max_attempts=1,tracing=False)
        def __init__(self):self.calls=0
        def interpret_with_telemetry(self,_notice):
            self.calls+=1
            if self.calls==2:raise KeyboardInterrupt()
            return FakeInterpretation(),{"status":"SUCCEEDED","actual_model":"mock-model","schema_version":"3.0",
                "usage_metadata":{"input_tokens":1,"output_tokens":1},"duration_seconds":0.01,
                "attempts":[{"raw_response":{"mock":True}}]}
    fake=FakeInterpreter()
    monkeypatch.setattr(llm,"interpreter_from_environment",lambda **_kwargs:fake)
    real_run=runner.subprocess.run
    def mocked_run(args,*pos,**kwargs):
        if "baseline_capture_worker.py" in str(args[1]):
            target=Path(args[3]);source=json.loads(Path(args[2]).read_text(encoding="utf-8"))
            for item in source:
                runner._reserve_call();runner._persist_capture(target,{**item,"prompt_name":"original",
                    "provider_status":"SUCCEEDED","parse_status":"SUCCEEDED","raw_extraction":FakeInterpretation().model_dump()})
            return subprocess.CompletedProcess(args,0,"","")
        return real_run(args,*pos,**kwargs)
    monkeypatch.setattr(runner.subprocess,"run",mocked_run)
    output=tmp_path/"interrupted.jsonl"
    with pytest.raises(KeyboardInterrupt):
        runner.capture(output,execute_live=True,authorized_calls=28)
    records=[json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert len(records)==13
    assert sum(row.get("prompt_name")=="revised" for row in records)==1
    assert json.loads(ledger.read_text(encoding="utf-8"))["reserved_calls"]==46


def test_mocked_diagnostic_pair_replays_original_and_revised_without_provider(tmp_path,monkeypatch):
    import subprocess
    from types import SimpleNamespace
    from evaluation.nlp_ingestion import diagnostic_pair as pair
    from src.maritime.agent import llm
    notice="Port Singapore is closed to arrivals from 2027-01-04T00:00Z until 2027-01-05T00:00Z."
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
    main_ledger=tmp_path/"historical.json";main_ledger.write_text('{"reserved_calls": 60}\n',encoding="utf-8")
    diagnostic=tmp_path/"diagnostic.json"
    captures=tmp_path/"pair.jsonl";report=tmp_path/"pair.json"
    monkeypatch.setattr(pair,"LEDGER",main_ledger);monkeypatch.setattr(pair,"DIAGNOSTIC_LEDGER",diagnostic)
    monkeypatch.setattr(pair,"DIAGNOSTIC_LOCK",tmp_path/"diagnostic.lock")
    monkeypatch.setattr(pair,"CAPTURES",captures);monkeypatch.setattr(pair,"REPORT",report)
    monkeypatch.setattr(pair,"_extract_baseline",lambda _root:None)
    class FakeInterpretation:
        def model_dump(self,mode=None):return raw
    class FakeInterpreter:
        config=SimpleNamespace(model="gpt-5.4-mini",temperature=0,timeout_seconds=60,max_output_tokens=4000,
            reasoning_effort="none",max_retries=0,max_attempts=1,tracing=False)
        prompt_sha256="revised-mock-hash"
        def interpret_with_telemetry(self,_notice):
            return FakeInterpretation(),{"status":"SUCCEEDED","actual_model":"gpt-5.4-mini-test",
                "schema_version":"3.0","usage_metadata":{"input_tokens":20,"output_tokens":10},
                "duration_seconds":0.1,"attempts":[{"raw_response":{"mock":True}}]}
    monkeypatch.setattr(llm,"interpreter_from_environment",lambda **_kwargs:FakeInterpreter())
    real_run=pair.subprocess.run
    def mocked_run(args,*pos,**kwargs):
        if "baseline_capture_worker.py" in str(args[1]):
            row={"case_id":"S01","notice":notice,"preferences":{},"historical":False,
                "prompt_name":"original","provider_status":"SUCCEEDED","parse_status":"SUCCEEDED",
                "raw_extraction":raw,"actual_model":"gpt-5.4-mini-test","requested_model":"gpt-5.4-mini",
                "schema_version":"3.0","prompt_sha256":"original-mock-hash",
                "model_usage":{"input_tokens":20,"output_tokens":10,"total_tokens":30},
                "latency_seconds":0.1,"generation_settings":{"temperature":0,"timeout_seconds":60,
                    "max_output_tokens":4000,"reasoning_effort":"none","provider_retries":0,
                    "interpretation_attempts":1,"external_tracing":False},"telemetry":{"attempts":[{}]}}
            pair._persist_capture(Path(args[2+1]),row)
            return subprocess.CompletedProcess(args,0,"","")
        if args[:2]==["git","rev-parse"]:return subprocess.CompletedProcess(args,0,"mock-revision\n","")
        return real_run(args,*pos,**kwargs)
    monkeypatch.setattr(pair.subprocess,"run",mocked_run)
    result=pair.run()
    assert [call["prompt_name"] for call in result["calls"]]==["original","revised"]
    assert all(call["provider_status"]==call["parse_status"]=="SUCCEEDED" for call in result["calls"])
    assert all(call["offline_replay"]["task_success"]["accuracy"]==1.0 for call in result["calls"])
    assert len(captures.read_text(encoding="utf-8").splitlines())==2
    assert json.loads(main_ledger.read_text(encoding="utf-8"))["reserved_calls"]==60
    final_ledger=json.loads(diagnostic.read_text(encoding="utf-8"))
    assert final_ledger["reserved_calls"]==2
    assert len(final_ledger["calls"])==2


def test_historical_regressions_have_explicit_separate_scoring(tmp_path):
    from evaluation.nlp_ingestion.evaluation_runner import score_historical
    expectations=json.loads((ROOT.parents[1]/"examples/phase6/live_dev/expected_interpretations/expectations.json").read_text(encoding="utf-8"))
    rows=[]
    for case_id,expected in expectations.items():
        if case_id not in {"D02","D03","D07","D11"}:continue
        rows.append({"case_id":case_id,"prompt_name":"revised","validator_name":"revised",
            "provider_status":"SUCCEEDED","parse_status":"SUCCEEDED","execution_decision":"READY",
            "raw_extraction":{"extracted_preferences":expected.get("expected_extracted_preferences",{})},
            "normalized_interpretation":{"execution_readiness":"READY","events":expected["events"]}})
    source=tmp_path/"replay.jsonl";output=tmp_path/"historical.json"
    source.write_text("".join(json.dumps(row)+"\n" for row in rows),encoding="utf-8")
    result=score_historical(source,output)
    assert result["cases_expected"]==4 and result["cases_passed"]==4
    assert output.exists()
