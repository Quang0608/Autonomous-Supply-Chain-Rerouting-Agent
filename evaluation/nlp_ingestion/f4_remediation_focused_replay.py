"""Offline boundary replay for the focused F4 remediation captures."""
import json

from .evaluation_runner import REPO, _run_revised
from .f4_integrated import _comparable, rows
from .final_experiment_runner import _append_durable, _historical_inputs


CAPTURES = REPO / "reports/phase6_2F4_remediation_focused_captures.jsonl"
REPLAY = REPO / "reports/phase6_2F4_remediation_focused_replay.jsonl"


class BorrowedRepository:
    def __init__(self, repository):
        self.repository = repository

    def __getattr__(self, key):
        return getattr(self.repository, key)

    def close(self):
        pass


def main():
    from dotenv import load_dotenv
    from src.maritime.repository import open_maritime_repository

    load_dotenv(REPO / ".env.benchmark", override=False)
    captures = rows(CAPTURES)
    if [row["case_id"] for row in captures] != ["S02", "P10", "U01", "U02", "D12"]:
        raise ValueError("Focused capture coverage or order does not match the authorized plan.")
    if REPLAY.exists():
        raise ValueError("Focused replay already exists; refusing to overwrite evidence.")
    data = REPO / "data/builds/research_1500"
    neo = open_maritime_repository("neo4j", data)
    local = open_maritime_repository("json", data)
    try:
        if neo.get_port_entity_metadata() != local.get_port_entity_metadata():
            raise RuntimeError("Live F3 metadata differs from JSON.")
        for row in captures:
            if row["provider_status"] != "SUCCEEDED" or row["parse_status"] != "SUCCEEDED":
                raise RuntimeError(f"Cannot replay failed capture {row['case_id']}.")
            graph = _run_revised(row, backend="neo4j", repository_factory=lambda _: BorrowedRepository(neo))
            offline = _run_revised(row, repository_factory=lambda _: BorrowedRepository(local))
            if graph["execution_decision"] != offline["execution_decision"]:
                raise RuntimeError(f"JSON/Neo4j readiness mismatch: {row['case_id']}.")
            if _comparable(graph) != _comparable(offline):
                raise RuntimeError(f"JSON/Neo4j normalization mismatch: {row['case_id']}.")
            saved = {"case_id": row["case_id"], "neo4j": graph, "json": offline}
            _append_durable(REPLAY, saved)
            response = graph.get("response") or {}
            print(json.dumps({
                "case_id": row["case_id"],
                "execution_decision": graph["execution_decision"],
                "event_count": len((graph.get("normalized_interpretation") or {}).get("events", [])),
                "unsupported_conditions": (graph.get("normalized_interpretation") or {}).get("unsupported_conditions", []),
                "user_message": response.get("message") if isinstance(response, dict) else None,
                "execution_nodes": graph.get("execution_nodes", []),
            }, ensure_ascii=False), flush=True)
    finally:
        neo.close()
        local.close()


if __name__ == "__main__":
    main()
