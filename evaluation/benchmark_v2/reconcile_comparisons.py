"""Normalize production comparisons offline using persisted checkpoints."""
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evaluation.benchmark_v2.artifacts import BENCHMARK, SCENARIOS, guard_mutation, read, verify_frozen_inputs, write_json
from evaluation.benchmark_v2.build_reports import production_scores
from evaluation.benchmark_v2.route_validation import RouteValidator
from evaluation.benchmark_v2.scoring_contract import candidate, expected_behavior, observations


def main():
    guard_mutation(BENCHMARK)
    verify_frozen_inputs()
    validator = RouteValidator()
    for sid in SCENARIOS:
        folder = BENCHMARK / "scenarios" / sid
        model = candidate(folder)
        observed = observations(folder, model)
        scores = production_scores(model, observed, expected_behavior(model, observed), validator)
        path = folder / "comparison.json"
        comparison = read(path)
        if sid == "SC-005":
            # The original comparison is pinned by the expanded diagnostic.
            # The normalized metrics are emitted separately by build_reports.
            continue
        if model["review"]["status"] == "APPROVED":
            if comparison["metrics"]["affected_shipment"] != scores["affected"]:
                raise ValueError(f"{sid}: preserve approved comparison evidence")
            continue
        comparison["phase3"]["membership_metrics"] = scores["affected"]
        comparison["metrics"]["affected_shipment"] = scores["affected"]
        write_json(path, comparison)
        print(f"{sid}: exact set={scores['affected']['exact_set_match']}, F1={scores['affected']['f1']}")


if __name__ == "__main__":
    main()
