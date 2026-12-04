"""Import and audit the frozen research_1500 graph in the isolated benchmark DB."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from maritime.neo4j_benchmark import (  # noqa: E402
    DEFAULT_DATABASE, DEFAULT_URI, _guard_target, audit, connection_settings,
    import_benchmark, load_inputs, write_report,
)
from maritime.supplier import locate_csv  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("import", "audit"))
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data/builds/research_1500")
    parser.add_argument("--upstream", type=Path, help="AlMahri repository or source CSV path")
    parser.add_argument("--uri", default=DEFAULT_URI)
    parser.add_argument("--database", default=DEFAULT_DATABASE)
    parser.add_argument("--report", type=Path,
                        default=ROOT / "data/benchmark-results/neo4j_research_1500_parity.json")
    args = parser.parse_args()

    _guard_target(args.uri, args.database)
    source_csv = locate_csv(ROOT, str(args.upstream) if args.upstream else None)
    inputs = load_inputs(args.data_dir, source_csv)
    uri, username, password = connection_settings(args.uri)
    try:
        from neo4j import GraphDatabase
    except ImportError as exc:
        raise SystemExit("Install the Neo4j driver: python -m pip install -r requirements.txt") from exc

    driver = GraphDatabase.driver(uri, auth=(username, password))
    try:
        driver.verify_connectivity()
        with driver.session(database="system") as system_session:
            database_row = system_session.run(
                "SHOW DATABASES YIELD name, currentStatus "
                "WHERE name = $name RETURN name, currentStatus",
                name=args.database,
            ).single()
        if not database_row or database_row["currentStatus"] != "online":
            raise RuntimeError(f"Benchmark database {args.database!r} is not online")
        if args.action == "import":
            report = import_benchmark(driver, args.database, inputs)
        else:
            report = audit(driver, args.database, inputs)
        write_report(args.report, report)
        action = f"; import_action={report['import_action']}" if "import_action" in report else ""
        print(f"{report['result']}: {report['mismatch_count']} mismatches{action}; report={args.report}")
        return 0 if report["result"] == "PASS" else 1
    finally:
        driver.close()


if __name__ == "__main__":
    raise SystemExit(main())
