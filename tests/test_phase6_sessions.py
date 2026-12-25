"""Native LangGraph checkpoint, interruption, ownership, and budget tests."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import subprocess
import sys
from threading import Barrier

import pytest

from src.maritime.agent.interpretation import MockNoticeInterpreter
from src.maritime.agent.models import NoticeInterpretation
from src.maritime.agent.sessions import SessionError, SessionRegistry
from src.maritime.agent.workflow import AgentConfig, MaritimeAgent

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "tests/fixtures/phase4/minimal"
POLICY = ROOT / "config/recovery_policy.json"


def agent(tmp_path, interpretation, **options):
    config = AgentConfig(DATASET, POLICY, tmp_path / "runs", **options)
    return MaritimeAgent(config, MockNoticeInterpreter(NoticeInterpretation.model_validate(interpretation)))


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
    assert waiting.pending_clarification["kind"] == "COMPLETE_CORRECTED_REQUEST_REQUIRED"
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
        "--fixture", str(ROOT / "tests/fixtures/phase6/clarification.json"),
        "--dataset", str(DATASET), "--output", str(tmp_path / "runs"),
        "--session-action", "inspect", "--session-id", waiting.session_id,
    ], cwd=ROOT, capture_output=True, text=True, check=True)
    state = json.loads(result.stdout)
    assert state["status"] == "WAITING_FOR_USER"
    assert state["pending_clarification"]["kind"] == "COMPLETE_CORRECTED_REQUEST_REQUIRED"
    assert state["checkpoint"]["session_id"] == waiting.session_id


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
