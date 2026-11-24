"""Compare JSON and isolated Neo4j Phase 3/4 behavior for the six frozen scenarios."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from maritime.phase3 import analyze, load_json
from maritime.phase4 import policy_at, recover
from maritime.repository import open_maritime_repository

SCENARIOS = ("SC-001", "SC-002", "SC-004", "SC-007", "SC-008", "SC-012")


def differences(left, right, path="$", out=None):
    out = [] if out is None else out
    if type(left) is not type(right):
        out.append({"path": path, "json_type": type(left).__name__, "neo4j_type": type(right).__name__})
    elif isinstance(left, dict):
        for key in sorted(left.keys() | right.keys()):
            if key not in left or key not in right:
                out.append({"path": f"{path}.{key}", "json_present": key in left, "neo4j_present": key in right})
            else:
                differences(left[key], right[key], f"{path}.{key}", out)
    elif isinstance(left, list):
        if len(left) != len(right):
            out.append({"path": path, "json_length": len(left), "neo4j_length": len(right)})
        for index, (a, b) in enumerate(zip(left, right)):
            differences(a, b, f"{path}[{index}]", out)
    elif left != right:
        out.append({"path": path, "json_value": left, "neo4j_value": right})
    return out


def timed(function):
    start = perf_counter()
    value = function()
    return value, round(perf_counter() - start, 6)


def main():
    dataset = ROOT / "data/builds/research_1500"
    scenarios = {sid: load_json(ROOT / f"examples/phase5/{sid}/scenario.json") for sid in SCENARIOS}
    policy = policy_at(ROOT / "config/recovery_policy.json")
    json_repo = open_maritime_repository("json", dataset)
    neo_repo = open_maritime_repository("neo4j", dataset)
    report = {
        "schema_version": "1.0", "task": "Phase 5.2f-B JSON/Neo4j runtime comparison",
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "dataset_manifest_sha256": json_repo.dataset_manifest_sha256,
        "canonical_file_sha256": json_repo.canonical_file_sha256,
        "neo4j_target": neo_repo.target_identity,
        "scenario_ids": list(SCENARIOS), "results": {}, "mismatch_count": 0,
    }
    try:
        for sid, raw in scenarios.items():
            row = {}
            json_p3, row["json_phase3_seconds"] = timed(lambda: analyze(dataset, raw, repository=json_repo, investigation="full"))
            neo_p3_full, row["neo4j_phase3_full_seconds"] = timed(lambda: analyze(dataset, raw, repository=neo_repo, investigation="full"))
            neo_p3_target, row["neo4j_phase3_targeted_seconds"] = timed(lambda: analyze(dataset, raw, repository=neo_repo, investigation="targeted"))
            p3_diff = differences(json_p3, neo_p3_full)
            p3_target_diff = differences(json_p3, neo_p3_target)

            json_p4, row["json_phase4_seconds"] = timed(lambda: recover(dataset, raw, policy, repository=json_repo))
            neo_p4_first, row["neo4j_phase4_first_seconds"] = timed(lambda: recover(dataset, raw, policy, repository=neo_repo))
            neo_p4_second, row["neo4j_phase4_repeat_seconds"] = timed(lambda: recover(dataset, raw, policy, repository=neo_repo))
            p4_diff = differences(json_p4, neo_p4_first)
            repeat_diff = differences(neo_p4_first, neo_p4_second)
            candidate_diag = dict(neo_repo.last_investigation)
            all_diffs = p3_diff + p3_target_diff + p4_diff + repeat_diff
            row.update({
                "phase3_full_equivalent": not p3_diff,
                "phase3_targeted_equivalent": not p3_target_diff,
                "phase4_equivalent": not p4_diff,
                "neo4j_repeat_deterministic": not repeat_diff,
                "phase3_differences": p3_diff,
                "phase3_targeted_differences": p3_target_diff,
                "phase4_differences": p4_diff,
                "repeat_differences": repeat_diff,
                "candidate_investigation": candidate_diag,
                "phase3_impacted_shipments": len(json_p3[1]),
                "phase4_recovery_statuses": json_p4["summary"]["statuses"],
                "phase4_search_diagnostics": json_p4["summary"]["search_diagnostics"],
            })
            report["mismatch_count"] += len(all_diffs)
            report["results"][sid] = row
        report["result"] = "PASS" if report["mismatch_count"] == 0 else "FAIL"
        out = ROOT / "data/benchmark-results/phase5_2f_b_runtime_comparison.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"result": report["result"], "mismatch_count": report["mismatch_count"],
                          "report": str(out), "scenarios": {
                              sid: {k: v for k, v in result.items() if k.endswith("equivalent") or k == "candidate_investigation"}
                              for sid, result in report["results"].items()}}, indent=2))
        return 0 if report["result"] == "PASS" else 1
    finally:
        json_repo.close()
        neo_repo.close()


if __name__ == "__main__":
    raise SystemExit(main())
