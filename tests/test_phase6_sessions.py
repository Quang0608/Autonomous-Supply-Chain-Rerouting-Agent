"""Native LangGraph checkpoint, interruption, ownership, and budget tests."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import shutil
import subprocess
import sys
from threading import Barrier
from time import sleep

import pytest

from src.maritime.agent.interpretation import MockNoticeInterpreter
from src.maritime.agent.interpretation import ScriptedFollowUpInterpreter
from src.maritime.agent.models import NoticeInterpretation, PendingQuestion
from src.maritime.agent.sessions import SessionError, SessionRegistry
from src.maritime.agent.workflow import AgentConfig, MaritimeAgent, _fast_followup, _normalize_followup_event_row

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "tests/fixtures/phase4/minimal"
POLICY = ROOT / "config/recovery_policy.json"


def agent(tmp_path, interpretation, **options):
    config = AgentConfig(DATASET, POLICY, tmp_path / "runs", **options)
    return MaritimeAgent(config, MockNoticeInterpreter(NoticeInterpretation.model_validate(interpretation)))


def contextual_agent(tmp_path, interpretation, followup):
    config = AgentConfig(DATASET, POLICY, tmp_path / "runs")
    return MaritimeAgent(config, MockNoticeInterpreter(NoticeInterpretation.model_validate(interpretation)),
                         followup_interpreter=followup)


def clarified():
    return {"events": [{"type": "PORT_CLOSURE"}]}


def complete_closure():
    return {"events": [{
        "type": "PORT_CLOSURE", "target_port_id": "P-A", "affected_operations": ["DEPARTURE"],
        "start_time": "2025-01-02T00:00:00Z", "end_time": "2025-01-02T12:00:00Z",
    }]}


def test_native_interrupt_checkpoint_and_resume_after_new_process(tmp_path):
    first = agent(tmp_path, clarified())
    waiting = first.start_session({"notice": "Port closure notice"})
    assert waiting.status == "WAITING_FOR_USER"
    assert waiting.pending_clarification["kind"] == "REPLY_OR_REPLACE_REQUEST"
    assert waiting.checkpoint["unresolved_fields"]
    assert waiting.checkpoint["session_id"] == waiting.session_id

    second = agent(tmp_path, complete_closure())
    inspected = second.inspect_session(waiting.session_id)
    assert inspected.pending_clarification == waiting.pending_clarification
    resumed = second.resume_session(waiting.session_id, {"notice": "Corrected complete port closure notice"})
    assert resumed.status == "COMPLETED"
    assert resumed.counters["turns"] == 2
    assert resumed.checkpoint["current_stage"] == "finalize_response"
    assert len(resumed.checkpoint["session_evidence_refs"]) > len(waiting.checkpoint["session_evidence_refs"])


def test_checkpoint_is_inspectable_in_separate_process(tmp_path):
    current = agent(tmp_path, clarified())
    waiting = current.start_session({"notice": "Persist across OS process restart"})
    result = subprocess.run([
        sys.executable, str(ROOT / "scripts/phase6_agent.py"),
        "--interpreter", "llm",
        "--dataset", str(DATASET), "--output", str(tmp_path / "runs"),
        "--session-action", "inspect", "--session-id", waiting.session_id,
    ], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr + result.stdout
    state = json.loads(result.stdout)
    assert state["status"] == "WAITING_FOR_USER"
    assert state["pending_clarification"]["kind"] == "REPLY_OR_REPLACE_REQUEST"
    assert state["checkpoint"]["session_id"] == waiting.session_id


def test_natural_reply_resumes_in_separate_process_without_provider_setup(tmp_path):
    followup_data = [{"intent": "ANSWER_CLARIFICATION", "updates": [
        {"event_id": "PLACEHOLDER", "field": "start_time", "value": "2025-01-02T00:00:00Z"},
        {"event_id": "PLACEHOLDER", "field": "end_time", "value": "2025-01-02T12:00:00Z"},
        {"event_id": "PLACEHOLDER", "field": "affected_operations", "value": ["DEPARTURE"]},
    ]}]
    followup = ScriptedFollowUpInterpreter(followup_data)
    current = contextual_agent(tmp_path, {"events": [{"type": "PORT_CLOSURE", "target_port_id": "P-A"}]}, followup)
    waiting = current.start_session({"notice": "P-A closure, details to follow"})
    event_id = waiting.checkpoint["event_ids"][0]
    followup_data[0]["updates"] = [
        {**update, "event_id": event_id} for update in followup_data[0]["updates"]
    ]
    fixture_path = tmp_path / "followup.json"
    fixture_path.write_text(json.dumps(followup_data), encoding="utf-8")
    policy_path = tmp_path / "policy.json"
    shutil.copyfile(POLICY, policy_path)
    result = subprocess.run([
        sys.executable, str(ROOT / "scripts/phase6_agent.py"),
        "--fixture", str(ROOT / "tests/fixtures/phase6/clarification.json"),
        "--followup-fixture", str(fixture_path), "--dataset", str(DATASET), "--policy", str(policy_path),
        "--output", str(tmp_path / "runs"), "--session-action", "resume",
        "--session-id", waiting.session_id, "--reply", "The closure is noon to midnight on Jan 2, departures only",
    ], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode in {0, 2}, result.stderr
    assert result.stdout.strip(), f"returncode={result.returncode}, stderr={result.stderr!r}"
    resumed = json.loads(result.stdout)
    assert resumed["checkpoint"]["validated_scenario"] is not None
    event = resumed["checkpoint"]["validated_scenario"]["events"][0]
    assert event["start_time"] == "2025-01-02T00:00:00Z"
    assert event["end_time"] == "2025-01-02T12:00:00Z"
    assert event["affected_operations"] == ["DEPARTURE"]


def test_two_threads_have_independent_checkpoints(tmp_path):
    current = agent(tmp_path, clarified())
    first = current.start_session({"notice": "First port closure"})
    second = current.start_session({"notice": "Second port closure"})
    assert first.session_id != second.session_id
    assert first.checkpoint["request_id"] != second.checkpoint["request_id"]
    assert current.inspect_session(first.session_id).checkpoint["notice"] == "First port closure"
    assert current.inspect_session(second.session_id).checkpoint["notice"] == "Second port closure"


def test_completed_or_invalid_session_cannot_be_resumed(tmp_path):
    current = agent(tmp_path, {"events": [{"type": "PORT_CLOSURE", "unsupported_conditions": ["unknown"]}]})
    blocked = current.start_session({"notice": "Port closure and unknown condition"})
    assert blocked.status == "BLOCKED"
    with pytest.raises(SessionError, match="Only a session waiting"):
        current.resume_session(blocked.session_id, {"notice": "second notice"})


def test_unknown_session_is_typed(tmp_path):
    current = agent(tmp_path, clarified())
    with pytest.raises(SessionError) as error:
        current.inspect_session("unknown-thread")
    assert error.value.code == "UNKNOWN_SESSION"


def test_configuration_mismatch_blocks_before_resume_execution(tmp_path):
    initial = agent(tmp_path, clarified())
    waiting = initial.start_session({"notice": "Port closure notice"})
    changed = agent(tmp_path, complete_closure(), backend="json", expected_policy_sha256="0" * 64)
    with pytest.raises(SessionError) as error:
        changed.resume_session(waiting.session_id, {"notice": "Corrected complete request"})
    assert error.value.code == "CONFIGURATION_MISMATCH"
    assert initial.inspect_session(waiting.session_id).status == "BLOCKED"


def test_controller_budget_applies_on_initial_execution(tmp_path):
    current = agent(tmp_path, complete_closure(), max_controller_steps=1)
    stopped = current.start_session({"notice": "Complete closure"})
    assert stopped.status == "FAILED"
    assert stopped.stop_reason.endswith("BUDGET_EXHAUSTED")
    assert stopped.counters["controller_steps"] == 1
    assert not stopped.checkpoint.get("validated_scenario")


def test_only_one_concurrent_resume_claim_succeeds(tmp_path):
    current = agent(tmp_path, clarified())
    waiting = current.start_session({"notice": "Port closure notice"})
    registry = SessionRegistry(current.config.session_store_path)
    barrier = Barrier(2)

    def claim(owner):
        barrier.wait()
        try:
            registry.claim(waiting.session_id, waiting.revision, owner, owner,
                           {"controller_steps": 0, "tool_invocations": 0, "model_attempts": 0}, 4)
            return "CLAIMED"
        except SessionError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(claim, ("owner-a", "owner-b")))
    assert outcomes.count("CLAIMED") == 1
    assert set(outcomes) - {"CLAIMED"} <= {"SESSION_BUSY", "STALE_REVISION"}


def test_public_concurrent_resume_invokes_interpreter_once(tmp_path):
    class SlowFollowup(ScriptedFollowUpInterpreter):
        def interpret_followup(self, context):
            sleep(0.15)
            return super().interpret_followup(context)

    followup = SlowFollowup([{"intent": "IRRELEVANT"}, {"intent": "IRRELEVANT"}])
    current = contextual_agent(tmp_path, clarified(), followup)
    waiting = current.start_session({"notice": "Port closure notice"})
    barrier = Barrier(2)

    def resume():
        barrier.wait()
        try:
            return current.resume_session(waiting.session_id, "The sky is blue")
        except SessionError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: resume(), range(2)))
    assert sum(not isinstance(item, str) for item in outcomes) == 1
    assert len(followup.calls) == 1


def test_contextual_partial_replies_preserve_duration_and_complete_event(tmp_path):
    followup = ScriptedFollowUpInterpreter([])
    current = contextual_agent(tmp_path, {"events": [{
        "type": "PORT_CLOSURE", "duration_value": 3, "duration_unit": "DAYS",
    }]}, followup)
    waiting = current.start_session({"notice": "The port is closed for three days."})
    event_id = waiting.checkpoint["event_ids"][0]
    followup._outputs = [
        {"intent": "ANSWER_CLARIFICATION", "updates": [
            {"event_id": event_id, "field": "target_port_text", "value": "P-A"},
        ]},
        {"intent": "ANSWER_CLARIFICATION", "updates": [
            {"event_id": event_id, "field": "start_time_text", "value": "2025-01-02T00:00:00Z"},
            {"event_id": event_id, "field": "affected_operations", "value": ["ARRIVAL"]},
        ]},
    ]
    first = current.resume_session(waiting.session_id, "P-A")
    assert first.status == "WAITING_FOR_USER", first.checkpoint["final_response"]["summary"]
    assert len(first.checkpoint["user_turns"]) == 2
    completed = current.resume_session(waiting.session_id, "2025-01-02 00:00 UTC, arrivals only")
    assert completed.status == "COMPLETED"
    scenario = completed.checkpoint["validated_scenario"]
    assert scenario["events"][0]["target_port_id"] == "P-A"
    assert scenario["events"][0]["start_time"] == "2025-01-02T00:00:00Z"
    assert scenario["events"][0]["end_time"] == "2025-01-05T00:00:00Z"
    assert scenario["events"][0]["affected_operations"] == ["ARRIVAL"]
    assert len(completed.checkpoint["field_provenance"]) == 3


def test_clarification_reply_may_restate_an_unchanged_operation_scope(tmp_path):
    followup = ScriptedFollowUpInterpreter([])
    current = contextual_agent(tmp_path, {"events": [{
        "type": "PORT_CLOSURE", "target_port_text": "P-A", "affected_operations": ["ARRIVAL"],
    }]}, followup)
    waiting = current.start_session({"notice": "Port P-A will restrict arrivals soon."})
    assert waiting.status == "WAITING_FOR_USER"
    event_id = waiting.checkpoint["event_ids"][0]
    followup._outputs = [{"intent": "ANSWER_CLARIFICATION", "updates": [
        {"event_id": event_id, "field": "start_time", "value": "2025-09-23T00:00:00Z"},
        {"event_id": event_id, "field": "end_time", "value": "2025-09-25T00:00:00Z"},
        {"event_id": event_id, "field": "affected_operations", "value": ["ARRIVAL"]},
        {"event_id": event_id, "field": "operation_scope_status", "value": "EXPLICIT"},
    ]}]
    resumed = current.resume_session(waiting.session_id,
                                     "From 2025-09-23T00:00:00Z until 2025-09-25T00:00:00Z, arrivals only.")
    diagnostic = list((tmp_path / "runs").rglob("followup-validation-failure.json"))
    detail = diagnostic[0].read_text(encoding="utf-8") if diagnostic else "no failure diagnostic"
    assert resumed.status == "COMPLETED", resumed.checkpoint["final_response"]["summary"] + " " + detail
    event = resumed.checkpoint["validated_scenario"]["events"][0]
    assert event["affected_operations"] == ["ARRIVAL"]
    assert event["start_time"] == "2025-09-23T00:00:00Z"
    assert event["end_time"] == "2025-09-25T00:00:00Z"


def test_ambiguous_candidate_position_selects_only_presented_kg_identity(tmp_path):
    followup = ScriptedFollowUpInterpreter([])
    interpreted = {"events": [{"type": "PORT_CLOSURE", "target_port_text": "Port Alpha"}],
                   "ambiguous_information": [{
                       "event_index": 0, "field": "target_port_id", "code": "AMBIGUOUS_ENTITY",
                       "question": "Which port is affected?", "candidates": [
                           {"port_id": "P-A", "name": "Port Alpha", "country": "X"},
                           {"port_id": "P-B", "name": "Port Beta", "country": "Y"},
                       ],
                   }]}
    current = contextual_agent(tmp_path, interpreted, followup)
    waiting = current.start_session({"notice": "Port Alpha closure"})
    question = next((item for item in waiting.checkpoint["pending_questions"] if item["candidates"]), None)
    assert question is not None, (waiting.status, waiting.checkpoint.get("unresolved_fields"), waiting.checkpoint.get("pending_questions"))
    assert "P-A" in question["question"] and "P-B" in question["question"]
    resumed = current.resume_session(waiting.session_id, "the second port.")
    event = resumed.checkpoint["interpretation"]["events"][0]
    assert event["target_port_id"] == "P-B", repr(resumed.checkpoint.get("errors"))
    assert event["target_port_text"] is None
    assert followup.calls == []


def test_shared_candidate_name_stays_ambiguous_even_when_llm_picks_one(tmp_path):
    event_id = "will-be-replaced"
    followup = ScriptedFollowUpInterpreter([])
    interpreted = {"events": [{"type": "PORT_CLOSURE", "target_port_text": "Portland"}],
                   "ambiguous_information": [{
                       "event_index": 0, "field": "target_port_id", "code": "AMBIGUOUS_ENTITY",
                       "question": "Which Portland?", "candidates": [
                           {"port_id": "USPDX", "name": "Portland", "country": "USA"},
                           {"port_id": "GBPLY", "name": "Portland", "country": "UK"},
                       ],
                   }]}
    current = contextual_agent(tmp_path, interpreted, followup)
    waiting = current.start_session({"notice": "Portland port closure"})
    event_id = waiting.checkpoint["event_ids"][0]
    followup._outputs = [{"intent": "CONFIRM_CANDIDATE", "candidate_confirmations": [
        {"event_id": event_id, "candidate_id": "USPDX"},
    ]}]
    resumed = current.resume_session(waiting.session_id, "Portland")
    event = resumed.checkpoint["interpretation"]["events"][0]
    assert event["target_port_id"] is None
    assert event["target_port_text"] == "Portland"
    assert resumed.checkpoint["unresolved_fields"]


@pytest.mark.parametrize(("reply", "expected"), [
    ("Portland", None), ("USPDX", "USPDX"), ("Portland, USA", "USPDX"),
    ("Portland, UK", "GBPLY"), ("Portland, Canada", None),
])
def test_candidate_reply_requires_unique_name_or_consistent_geography(tmp_path, reply, expected):
    from src.maritime.agent.workflow import _candidate_selected_by_reply
    candidates = [
        {"port_id": "USPDX", "name": "Portland", "country": "USA"},
        {"port_id": "GBPLY", "name": "Portland", "country": "UK"},
    ]
    assert _candidate_selected_by_reply(candidates, reply) == expected


def test_exact_canonical_id_resolves_pending_entity_without_fuzzy_binding():
    question = PendingQuestion(question_id="q", field="target_port_id", event_id="event-1",
                              event_index=0, kind="MISSING", question="Which port?")
    proposal = _fast_followup({"pending_questions": [question]}, "SGSIN")
    assert proposal is not None
    assert proposal.updates[0].event_id == "event-1"
    assert proposal.updates[0].field == "target_port_text"
    assert proposal.updates[0].value == "SGSIN"


def test_multiple_updates_for_one_event_clear_all_answered_fields(tmp_path):
    followup = ScriptedFollowUpInterpreter([])
    current = contextual_agent(tmp_path, {"events": [{
        "type": "PORT_CLOSURE", "duration_value": 3, "duration_unit": "DAYS",
    }]}, followup)
    waiting = current.start_session({"notice": "The port is closed for three days."})
    event_id = waiting.checkpoint["event_ids"][0]
    followup._outputs = [{"intent": "ANSWER_CLARIFICATION", "updates": [
        {"event_id": event_id, "field": "target_port_text", "value": "P-A"},
        {"event_id": event_id, "field": "start_time_text", "value": "January 5, 2027 at midnight UTC"},
        {"event_id": event_id, "field": "affected_operations", "value": ["ARRIVAL"]},
    ]}]
    resumed = current.resume_session(waiting.session_id,
        "Singapore, starting January 5, 2027 at midnight UTC, arrivals only")
    event = resumed.checkpoint["interpretation"]["events"][0]
    assert resumed.status == "COMPLETED", resumed.checkpoint.get("errors")
    assert event["start_time"] == "2027-01-05T00:00:00Z"
    assert resumed.checkpoint["validated_scenario"]["events"][0]["end_time"] == "2027-01-08T00:00:00Z"
    assert event["affected_operations"] == ["ARRIVAL"]
    assert event["duration_value"] == 3
    assert not {"start_time", "affected_operations"} & set(event["unresolved_fields"])


def test_llm_preference_intent_cannot_relax_established_cost_limit(tmp_path):
    followup = ScriptedFollowUpInterpreter([])
    current = contextual_agent(tmp_path, clarified(), followup)
    waiting = current.start_session({"notice": "Port closure notice", "preferences": {
        "max_additional_cost_usd": 500,
    }})
    followup._outputs = [{"intent": "UPDATE_PREFERENCE", "preference_updates": [
        {"field": "max_additional_cost_usd", "value": 1000},
    ]}]
    confirmation = current.resume_session(waiting.session_id, "Find the best available route")
    assert confirmation.status == "WAITING_FOR_USER"
    assert confirmation.checkpoint["preferences"].as_dict()["max_additional_cost_usd"] == "500"
    assert any("Confirm explicitly" in question["question"]
               for question in confirmation.checkpoint["pending_questions"])
    applied = current.resume_session(waiting.session_id, "Yes, confirm")
    assert applied.checkpoint["preferences"].as_dict()["max_additional_cost_usd"] == "1000"
    assert applied.checkpoint["field_provenance"][-1]["authorization"] == "USER_EXPLICIT_CONFIRMATION"


def test_unrelated_followups_stop_after_bounded_no_progress(tmp_path):
    followup = ScriptedFollowUpInterpreter([
        {"intent": "IRRELEVANT"}, {"intent": "IRRELEVANT"},
    ])
    current = contextual_agent(tmp_path, clarified(), followup)
    waiting = current.start_session({"notice": "Port closure notice"})
    first = current.resume_session(waiting.session_id, "weather is sunny")
    assert first.status == "WAITING_FOR_USER"
    assert first.counters["consecutive_no_progress"] == 1, (first.checkpoint.get("followup_progress"),
        first.checkpoint.get("field_provenance"), first.checkpoint.get("unresolved_fields"),
        first.checkpoint.get("errors"))
    blocked = current.resume_session(waiting.session_id, "I like blue ships")
    assert blocked.status == "BLOCKED"
    assert blocked.stop_reason == "NO_PROGRESS_LIMIT"
    assert not blocked.checkpoint.get("validated_scenario")


def test_unsupported_followup_is_blocked_before_impact_analysis(tmp_path):
    followup = ScriptedFollowUpInterpreter([{
        "intent": "UNSUPPORTED", "unsupported_conditions": ["vessel collision response"],
    }])
    current = contextual_agent(tmp_path, clarified(), followup)
    waiting = current.start_session({"notice": "A port closure is being assessed"})
    blocked = current.resume_session(waiting.session_id, "Also coordinate vessel collision response")
    assert blocked.status == "BLOCKED"
    assert blocked.stop_reason == "UNSUPPORTED_FOLLOWUP_CONDITION"
    assert not blocked.checkpoint.get("validated_scenario")
    assert not blocked.checkpoint.get("impacts")


def test_no_affirmative_disruption_reply_stops_without_inventing_event(tmp_path):
    followup = ScriptedFollowUpInterpreter([])
    current = contextual_agent(tmp_path, {"events": []}, followup)
    waiting = current.start_session({"notice": "The operator report is inconclusive"})
    assert waiting.checkpoint["pending_questions"][0]["field"] == "event_confirmation"
    blocked = current.resume_session(waiting.session_id, "There was no active disruption.")
    assert blocked.status == "BLOCKED"
    assert blocked.stop_reason == "NO_AFFIRMATIVE_DISRUPTION"
    assert blocked.checkpoint["interpretation"]["events"] == []
    assert not followup.calls


def test_followup_written_time_requires_and_normalizes_explicit_timezone():
    zoned = _normalize_followup_event_row({"start_time_text": "October 1, 2025 at 08:00 +08:00"})
    assert zoned["start_time"] == "2025-10-01T00:00:00Z"
    missing_zone = _normalize_followup_event_row({"start_time_text": "October 1, 2025 at 08:00"})
    assert "start_time" not in missing_zone
