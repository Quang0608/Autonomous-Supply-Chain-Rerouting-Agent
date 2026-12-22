"""Replay and score F4 remediation captures against corrected development and historical sets."""
import json
from statistics import mean, median, quantiles

from dotenv import load_dotenv

from .evaluation_runner import REPO, _run_revised
from .f4_integrated import _comparable, _scoring_projection, _stage_scores, cases, rows
from .final_experiment_runner import _append_durable
from .metrics import score
from .rescore_corrected_dataset import _historical_cases, _score_historical


CAPTURES = REPO / "reports/phase6_2F4_remediation_full_captures.jsonl"
REPLAY = REPO / "reports/phase6_2F4_remediation_full_replay.jsonl"
RESULTS = REPO / "reports/phase6_2F4_remediation_full_results.json"


class BorrowedRepository:
    def __init__(self, repository):
        self.repository = repository

    def __getattr__(self, key):
        return getattr(self.repository, key)

    def close(self):
        pass


def main():
    from src.maritime.repository import open_maritime_repository

    load_dotenv(REPO / ".env.benchmark", override=False)
    groups = cases()
    captures = rows(CAPTURES)
    expected_ids = [item["case_id"] for split in ("development", "historical") for item in groups[split]]
    if len(expected_ids) != 36 or len(set(expected_ids)) != 36:
        raise ValueError("Expected 36 unique corrected development and historical cases.")
    if len(captures) != 36 or {row["case_id"] for row in captures} != set(expected_ids):
        raise ValueError("Capture coverage does not match corrected development and historical cases.")
    if REPLAY.exists() or RESULTS.exists():
        raise ValueError("Remediation evaluation artifacts already exist; refusing to overwrite.")

    data = REPO / "data/builds/research_1500"
    neo = open_maritime_repository("neo4j", data)
    local = open_maritime_repository("json", data)
    predictions = {}
    deltas = []
    try:
        if neo.get_port_entity_metadata() != local.get_port_entity_metadata():
            raise RuntimeError("Live F3 metadata differs from JSON.")
        for capture in captures:
            if capture["parse_status"] == "SUCCEEDED":
                graph = _run_revised(capture, backend="neo4j", repository_factory=lambda _: BorrowedRepository(neo))
                offline = _run_revised(capture, repository_factory=lambda _: BorrowedRepository(local))
                if _comparable(graph) != _comparable(offline):
                    deltas.append(capture["case_id"])
                for replay in (graph, offline):
                    downstream = "analyze_impact" in replay.get("execution_nodes", [])
                    if downstream != (replay.get("execution_decision") == "READY"):
                        raise RuntimeError(f"Readiness boundary mismatch: {capture['case_id']}.")
            else:
                graph = offline = None
            _append_durable(REPLAY, {"case_id": capture["case_id"], "neo4j": graph, "json": offline})
            prediction = ({**capture, **graph, "raw_extraction": _scoring_projection(capture)}
                          if graph is not None else {**capture, "execution_decision": None})
            predictions[capture["case_id"]] = prediction
            print(capture["case_id"], prediction.get("execution_decision"), flush=True)
    finally:
        neo.close()
        local.close()

    if deltas:
        raise RuntimeError(f"JSON and Neo4j replays differ for: {', '.join(deltas)}")
    dev = score(groups["development"], {r["case_id"]: predictions[r["case_id"]]
                                         for r in groups["development"]})
    historic = _score_historical(groups["historical"], [predictions[r["case_id"]]
                                                         for r in groups["historical"]])
    stage = _stage_scores({r["case_id"]: r for split in ("development", "historical")
                           for r in groups[split]}, predictions)
    captured = list(predictions.values())
    latencies = [row["latency_seconds"] for row in captured if row.get("latency_seconds") is not None]
    result = {
        "experiment": "phase6-2F4-remediation-final-configuration",
        "prompt_version": captures[0]["prompt_version"],
        "prompt_sha256": captures[0]["prompt_sha256"],
        "schema_version": captures[0]["schema_version"],
        "schema_sha256": captures[0]["schema_sha256"],
        "model": captures[0]["actual_model"],
        "generation_settings": captures[0]["generation_settings"],
        "json_neo4j_difference_case_ids": deltas,
        "development": dev,
        "historical": historic,
        "stage_rows": stage,
        "usage": {
            "captured_cases": len(captured),
            "provider_failures": sum(row["provider_status"] != "SUCCEEDED" for row in captured),
            "parse_failures": sum(row["provider_status"] == "SUCCEEDED" and row["parse_status"] != "SUCCEEDED" for row in captured),
            "input_tokens": sum((row.get("model_usage") or {}).get("input_tokens", 0) for row in captured),
            "output_tokens": sum((row.get("model_usage") or {}).get("output_tokens", 0) for row in captured),
            "total_tokens": sum((row.get("model_usage") or {}).get("total_tokens", 0) for row in captured),
            "mean_seconds": mean(latencies) if latencies else None,
            "median_seconds": median(latencies) if latencies else None,
            "p95_seconds": quantiles(latencies, n=100, method="inclusive")[94] if len(latencies) > 1 else None,
        },
    }
    RESULTS.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"development_success": dev.get("overall_task_success"),
                      "historical_passed": historic.get("task_success"),
                      "usage": result["usage"]}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
