"""Durable Phase 6 session lifecycle and safety regression tests."""
from pathlib import Path

import pytest

from src.maritime.agent.interpretation import MockNoticeInterpreter
from src.maritime.agent.models import NoticeInterpretation
from src.maritime.agent.sessions import SessionError, SessionStore
from src.maritime.agent.workflow import AgentConfig, MaritimeAgent

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "tests/fixtures/phase4/minimal"
POLICY = ROOT / "config/recovery_policy.json"


def agent(tmp_path, interpretation, **config_options):
    config = AgentConfig(DATASET, POLICY, tmp_path / "runs", **config_options)
    return MaritimeAgent(config, MockNoticeInterpreter(NoticeInterpretation.model_validate(interpretation)))


def test_waiting_session_resumes_after_new_agent_instance(tmp_path):
    first = agent(tmp_path, {"events": [{"type": "PORT_CLOSURE"}]})
    waiting = first.start_session({"notice": "Port closure notice"})
    assert waiting.status == "WAITING_FOR_USER"
    assert waiting.response["affected_shipment_ids"] is None

    second = agent(tmp_path, {"events": [{
        "type": "PORT_CLOSURE", "target_port_id": "P-A", "affected_operations": ["DEPARTURE"],
        "start_time": "2025-01-02T00:00:00Z", "end_time": "2025-01-02T12:00:00Z",
    }]})
    resumed = second.resume_session(waiting.session_id, {"notice": "Corrected complete port closure notice"})
    assert resumed.status == "COMPLETED"
    assert resumed.counters["turns"] == 2
    assert len(resumed.actions) == 2
    assert SessionStore(second.config.session_store_path).load(waiting.session_id) == resumed


def test_completed_session_cannot_be_resumed(tmp_path):
    current = agent(tmp_path, {"events": [{"type": "PORT_CLOSURE", "unsupported_conditions": ["unknown condition"]}]})
    session = current.start_session({"notice": "Port closure and unknown condition"})
    assert session.status == "BLOCKED"
    with pytest.raises(SessionError, match="Only a session waiting"):
        current.resume_session(session.session_id, {"notice": "second notice"})


def test_unknown_session_is_typed(tmp_path):
    current = agent(tmp_path, {"events": []})
    with pytest.raises(SessionError) as error:
        current.inspect_session("unknown-session")
    assert error.value.code == "UNKNOWN_SESSION"


def test_configuration_mismatch_stops_resume(tmp_path):
    initial = agent(tmp_path, {"events": [{"type": "PORT_CLOSURE"}]})
    waiting = initial.start_session({"notice": "Port closure notice"})
    changed = agent(tmp_path, {"events": []}, expected_policy_sha256="0" * 64)
    stopped = changed.resume_session(waiting.session_id, {"notice": "Corrected complete request"})
    assert stopped.status == "BLOCKED"
    assert stopped.stop_reason == "CONFIGURATION_MISMATCH"

