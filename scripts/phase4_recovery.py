"""Run deterministic constrained recovery for Phase 3 scenarios."""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from maritime.phase3 import load_json, validate_scenario
from maritime.phase4 import write_outputs
from maritime.repository import MaritimeRepositoryError, open_maritime_repository


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("validate-scenario", "recover", "run-examples"))
    parser.add_argument("--dataset", type=Path, default=ROOT/"data/builds/research_1500")
    parser.add_argument("--scenario", type=Path)
    parser.add_argument("--examples", type=Path, default=ROOT/"examples/phase3")
    parser.add_argument("--policy", type=Path, default=ROOT/"config/recovery_policy.json")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--backend", choices=("json", "neo4j"), default="json")
    parser.add_argument("--neo4j-uri", default=os.getenv("NEO4J_BENCHMARK_URI"))
    parser.add_argument("--neo4j-database", default=os.getenv("NEO4J_DATABASE"))
    parser.add_argument("--parity-report", type=Path,
                        help="Verified Phase 5.2f-A2 report; required by Neo4j runtime")
    parser.add_argument("--ranked", action="store_true", help="Return ranked alternatives (default: legacy single-best behavior)")
    parser.add_argument("--objective", choices=("MIN_COST", "EARLIEST_ETA", "MIN_LEGS"))
    parser.add_argument("--top-k", type=int)
    parser.add_argument("--max-additional-cost-usd", type=str)
    parser.add_argument("--max-transfers", type=int)
    parser.add_argument("--latest-arrival", help="Timezone-aware ISO-8601 timestamp")
    parser.add_argument("--diversity-mode", choices=("NONE", "ROUTE"))
    args = parser.parse_args()
    if args.command != "run-examples" and args.scenario is None:
        parser.error("--scenario is required")
    paths = sorted(args.examples.glob("*.json")) if args.command == "run-examples" else [args.scenario]
    ranked_requested = args.ranked or any(value is not None for value in (
        args.objective, args.top_k, args.max_additional_cost_usd, args.max_transfers,
        args.latest_arrival, args.diversity_mode))
    preferences = None
    if ranked_requested:
        from maritime.recovery_preferences import RecoveryPreferences
        preferences = RecoveryPreferences.from_mapping({
            key: value for key, value in {
                "objective": args.objective,
                "top_k": args.top_k,
                "max_additional_cost_usd": args.max_additional_cost_usd,
                "max_transfers": args.max_transfers,
                "latest_arrival": args.latest_arrival,
                "diversity_mode": args.diversity_mode,
            }.items() if value is not None
        })
    repository = open_maritime_repository(args.backend, args.dataset, uri=args.neo4j_uri,
                                          database=args.neo4j_database,
                                          parity_report_path=args.parity_report)
    try:
        ports, services = repository.get_ports(), repository.get_services()
        rows = []
        for path in paths:
            raw = load_json(path)
            validated = validate_scenario(raw, ports, services)
            if args.command == "validate-scenario":
                rows.append({"scenario_id": validated["scenario_id"], "validation_status": "passed",
                             "targets_checked": True})
                continue
            output = args.output or ROOT/"data/simulations/phase4"
            if args.command == "run-examples" or args.output is None:
                output = output/path.stem
            rows.append(write_outputs(args.dataset, raw, args.policy, output, repository=repository,
                                      preferences=preferences))
        print(json.dumps(rows if len(rows) != 1 else rows[0], indent=2))
        return 0
    finally:
        repository.close()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, KeyError, FileNotFoundError, json.JSONDecodeError,
            MaritimeRepositoryError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
