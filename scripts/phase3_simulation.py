"""Validate and run Phase 3 temporal disruption scenarios."""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from maritime.phase3 import ScenarioError, load_json, validate_scenario, write_outputs
from maritime.repository import MaritimeRepositoryError, open_maritime_repository


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("validate-scenario", "analyze-impact", "simulate-no-recovery"))
    parser.add_argument("--dataset", default=str(ROOT / "data/builds/research_1500"))
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--output", help="Output directory for analysis/simulation")
    parser.add_argument("--seed", type=int, default=42, help="Reserved for future stochastic extensions; current engine is deterministic")
    parser.add_argument("--backend", choices=("json", "neo4j"), default="json")
    parser.add_argument("--neo4j-uri", default=os.getenv("NEO4J_BENCHMARK_URI"))
    parser.add_argument("--neo4j-database", default=os.getenv("NEO4J_DATABASE"))
    parser.add_argument("--parity-report", type=Path,
                        help="Verified Phase 5.2f-A2 report; required by Neo4j runtime")
    args = parser.parse_args()
    dataset = Path(args.dataset)
    raw = load_json(Path(args.scenario))
    repository = open_maritime_repository(args.backend, dataset, uri=args.neo4j_uri,
                                          database=args.neo4j_database,
                                          parity_report_path=args.parity_report)
    try:
        ports, services = repository.get_ports(), repository.get_services()
        normalized = validate_scenario(raw, ports, services)
        if args.command == "validate-scenario":
            print(json.dumps({"validation_status": "passed", "scenario_id": normalized["scenario_id"], "events": len(normalized["events"]), "targets_checked": True}, indent=2))
            return 0
        output = Path(args.output) if args.output else ROOT / "data/simulations/phase3" / normalized["scenario_id"]
        summary = write_outputs(dataset, normalized, output, args.seed, repository=repository,
                                investigation="targeted" if args.backend == "neo4j" else "full")
        print(json.dumps({"output_directory": str(output), "summary": summary,
                          "repository_diagnostics": repository.last_investigation}, indent=2))
        return 0
    finally:
        repository.close()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ScenarioError, MaritimeRepositoryError, FileNotFoundError, KeyError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
