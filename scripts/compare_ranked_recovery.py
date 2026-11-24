"""Regression-check dynamic ranked recovery across JSON and benchmark Neo4j."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from maritime.phase3 import load_json
from maritime.phase4 import policy_at, recover_ranked
from maritime.repository import open_maritime_repository

SCENARIOS = ("SC-001", "SC-002", "SC-004", "SC-007", "SC-008", "SC-012")
CASES = {
    **{sid: {"objective": "MIN_COST", "top_k": 5} for sid in SCENARIOS},
    "SC-004:EARLIEST_ETA": {"objective": "EARLIEST_ETA", "top_k": 5},
    "SC-004:MIN_LEGS": {"objective": "MIN_LEGS", "top_k": 5},
    "SC-004:BUDGET_100": {"objective": "MIN_COST", "top_k": 5, "max_additional_cost_usd": 100},
    "SC-004:LATEST_MAR01": {"objective": "EARLIEST_ETA", "top_k": 5,
                             "latest_arrival": "2025-03-01T00:00:00Z"},
}


def compare(left, right, path="$", mismatches=None):
    mismatches = [] if mismatches is None else mismatches
    if type(left) is not type(right):
        mismatches.append({"path": path, "json_type": type(left).__name__, "neo4j_type": type(right).__name__})
    elif isinstance(left, dict):
        for key in sorted(left.keys() | right.keys()):
            if key not in left or key not in right:
                mismatches.append({"path": f"{path}.{key}", "json_present": key in left,
                                   "neo4j_present": key in right})
            else:
                compare(left[key], right[key], f"{path}.{key}", mismatches)
    elif isinstance(left, list):
        if len(left) != len(right):
            mismatches.append({"path": path, "json_length": len(left), "neo4j_length": len(right)})
        for index, (a, b) in enumerate(zip(left, right)):
            compare(a, b, f"{path}[{index}]", mismatches)
    elif left != right:
        mismatches.append({"path": path, "json_value": left, "neo4j_value": right})
    return mismatches


def run(repo, dataset, raw, policy, preferences):
    started = perf_counter()
    result = recover_ranked(dataset, raw, policy, preferences=preferences, repository=repo)
    return result, round(perf_counter() - started, 6)


def main():
    dataset = ROOT / "data/builds/research_1500"
    policy = policy_at(ROOT / "config/recovery_policy.json")
    json_repo = open_maritime_repository("json", dataset)
    neo_repo = open_maritime_repository("neo4j", dataset)
    report = {"schema_version": "1.0", "task": "Phase 5.2f-C ranked recovery backend equivalence",
              "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
              "dataset_manifest_sha256": json_repo.dataset_manifest_sha256,
              "canonical_file_sha256": json_repo.canonical_file_sha256,
              "neo4j_target": neo_repo.target_identity, "cases": {}, "mismatch_count": 0}
    try:
        for case_id, prefs in CASES.items():
            sid = case_id.split(":", 1)[0]
            raw = load_json(ROOT / f"examples/phase5/{sid}/scenario.json")
            json_result, json_seconds = run(json_repo, dataset, raw, policy, prefs)
            neo_result, neo_seconds = run(neo_repo, dataset, raw, policy, prefs)
            neo_repeat, repeat_seconds = run(neo_repo, dataset, raw, policy, prefs)
            backend_differences = compare(json_result, neo_result)
            repeat_differences = compare(neo_result, neo_repeat)
            report["mismatch_count"] += len(backend_differences) + len(repeat_differences)
            shipment_rows = {row["shipment_id"]: row for row in neo_result["ranked_recovery"]["results"]}
            demo = shipment_rows.get("SHIP-000005") if sid == "SC-004" else None
            report["cases"][case_id] = {
                "preferences": prefs,
                "json_seconds": json_seconds, "neo4j_seconds": neo_seconds,
                "neo4j_repeat_seconds": repeat_seconds,
                "backend_equivalent": not backend_differences,
                "neo4j_repeat_deterministic": not repeat_differences,
                "backend_differences": backend_differences,
                "repeat_differences": repeat_differences,
                "json_search_completeness": json_result["ranked_recovery"]["search_completeness_summary"],
                "neo4j_search_completeness": neo_result["ranked_recovery"]["search_completeness_summary"],
                "shipments_with_alternatives": sum(bool(row["ranked_alternatives"])
                                                    for row in neo_result["ranked_recovery"]["results"]),
                "ship_000005": (None if demo is None else {
                    "recovery_status": demo["recovery_status"],
                    "search_completeness_status": demo["search_completeness_status"],
                    "search_diagnostics": demo["search_diagnostics"],
                    "ranked_alternatives": demo["ranked_alternatives"],
                    "raw_timed_candidate_order": demo["raw_timed_candidate_order"],
                }),
            }
        report["result"] = "PASS" if report["mismatch_count"] == 0 else "FAIL"
        target = ROOT / "data/benchmark-results/phase5_2f_c_ranked_comparison.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
        summary = {key: {"backend_equivalent": value["backend_equivalent"],
                         "neo4j_repeat_deterministic": value["neo4j_repeat_deterministic"],
                         "shipments_with_alternatives": value["shipments_with_alternatives"],
                         "ship_000005": (None if value["ship_000005"] is None else {
                             "status": value["ship_000005"]["recovery_status"],
                             "completeness": value["ship_000005"]["search_completeness_status"],
                             "alternatives": len(value["ship_000005"]["ranked_alternatives"]),
                         })} for key, value in report["cases"].items()}
        print(json.dumps({"result": report["result"], "mismatch_count": report["mismatch_count"],
                          "report": str(target), "cases": summary}, indent=2))
        return 0 if report["result"] == "PASS" else 1
    finally:
        json_repo.close()
        neo_repo.close()


if __name__ == "__main__":
    raise SystemExit(main())
