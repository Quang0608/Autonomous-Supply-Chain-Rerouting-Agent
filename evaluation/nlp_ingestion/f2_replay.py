"""Replay the persisted F2 captures through deterministic normalization only."""
from __future__ import annotations

import json
from pathlib import Path

from evaluation.nlp_ingestion.evaluation_runner import REPO
from src.maritime.agent.interpretation import (
    CanonicalEntities, normalize_requested_objectives, prepare_events,
    unexplained_conditions,
)
from src.maritime.agent.llm import PROMPT_SHA256, PROVIDER_SCHEMA_SHA256
from src.maritime.agent.models import NoticeInterpretation
from src.maritime.repository import JsonMaritimeRepository

CAPTURE_FILES = [
    REPO / "reports/nlp_ingestion_f2_focused_captures.jsonl",
    REPO / "reports/nlp_ingestion_f2_d12_prompt_check.jsonl",
    REPO / "reports/nlp_ingestion_f2_d12_prompt_check_b.jsonl",
]


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _replay(row: dict, entities: CanonicalEntities) -> dict:
    interpretation = NoticeInterpretation.model_validate(row["raw_extraction"])
    events, unresolved = prepare_events(interpretation, row["case_id"], row["notice"], entities=entities)
    preferences, objective_unresolved = normalize_requested_objectives(interpretation)
    unresolved.extend(objective_unresolved)
    unsupported = unexplained_conditions(interpretation,
        [condition for event in interpretation.events for condition in event.unsupported_conditions])
    gate = "REJECT" if unsupported else "CLARIFY" if unresolved else "READY"
    return {"case_id": row["case_id"], "prompt_version": row["prompt_version"],
        "prompt_sha256": row["prompt_sha256"], "provider_status": row["provider_status"],
        "parse_status": row["parse_status"], "canonical_events": events,
        "preferences": preferences, "unresolved_fields": [item.model_dump(mode="json") for item in unresolved],
        "unsupported_conditions": unsupported,
        "assistant_directed_instructions": interpretation.assistant_directed_instructions,
        "execution_gate": gate, "model_usage": row["model_usage"],
        "latency_seconds": row["latency_seconds"]}


def replay() -> dict:
    repository = JsonMaritimeRepository(REPO / "data/builds/research_1500")
    entities = CanonicalEntities(repository)
    captured = [row for path in CAPTURE_FILES for row in _rows(path)]
    reports = [_replay(row, entities) for row in captured]
    result = {"schema_version": "nlp-f2-normalization-replay/1",
        "prompt_version_current": "maritime-notice-interpreter-v5-phase6-2F2b",
        "prompt_sha256_current": PROMPT_SHA256,
        "schema_sha256_current": PROVIDER_SCHEMA_SHA256,
        "execution_scope": "offline extraction/normalization/entity-resolution gate only; no Phase 3 impact analysis or Phase 4 recovery",
        "case_results": reports}
    target = REPO / "reports/nlp_ingestion_f2_replay.json"
    target.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"cases": len(reports), "gates": {gate: sum(r["execution_gate"] == gate for r in reports)
        for gate in ("READY", "CLARIFY", "REJECT")}, "output": str(target)}))
    return result


if __name__ == "__main__":
    replay()
