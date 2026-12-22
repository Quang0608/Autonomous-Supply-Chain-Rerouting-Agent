"""Update and verify entity metadata on the isolated operational Neo4j graph."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from maritime.neo4j_benchmark import (DEFAULT_DATABASE, DEFAULT_URI, audit,
    connection_settings, load_inputs)
from maritime.port_metadata import enrich_ports
from maritime.repository import JsonMaritimeRepository, Neo4jMaritimeRepository
from maritime.phase3 import analyze, load_json
from maritime.phase4 import policy_at, recover
from maritime.supplier import locate_csv
from maritime.agent.entity_linking import EntityLinker


def verify(driver, database, inputs):
    before = audit(driver, database, inputs)
    if before["result"] != "PASS":
        raise RuntimeError("Canonical preflight failed. No graph writes were made.")
    with driver.session(database=database) as session:
        ports = inputs["datasets"]["ports.json"]
        first = enrich_ports(session, ports)
        if first["missing"] or first["conflicting"]:
            raise RuntimeError(json.dumps(first))
        second = enrich_ports(session, ports)
    after = audit(driver, database, inputs)
    for key in ("actual_node_counts", "actual_relationship_counts"):
        if before["dataset"][key] != after["dataset"][key]:
            raise RuntimeError(f"Graph changed {key}.")
    if after["result"] != "PASS" or any(second[key] for key in ("updated", "missing", "conflicting")):
        raise RuntimeError("Enrichment failed operational integrity or idempotence verification.")
    neo = Neo4jMaritimeRepository(driver, database, inputs["data_dir"], after["database_target"],
                                  after, inputs["manifest_sha256"], inputs["canonical_sha256"])
    local = JsonMaritimeRepository(inputs["data_dir"])
    graph_metadata = neo.get_port_entity_metadata()
    if graph_metadata != local.get_port_entity_metadata():
        raise RuntimeError("Port entity metadata differs across backends.")
    linkers = [EntityLinker(repo.get_ports(), repo.get_services(), repo.get_port_entity_metadata())
               for repo in (neo, local)]
    count = 0
    cases_path = ROOT / "evaluation/entity_linking/cases.jsonl"
    for line in cases_path.read_text(encoding="utf-8").splitlines():
        case = json.loads(line)
        left, right = [getattr(linker, case["kind"])(**case["input"]) for linker in linkers]
        if left != right:
            raise RuntimeError(f"Backend entity linking mismatch on {case['case_id']}.")
        count += 1
    scenario = load_json(ROOT / "examples/phase5/SC-001/scenario.json")
    policy_path = ROOT / "config/recovery_policy.json"
    policy = policy_at(policy_path)
    impact = [analyze(inputs["data_dir"], scenario, repository=repo) for repo in (local, neo)]
    recovery = [recover(inputs["data_dir"], scenario, policy, repository=repo) for repo in (local, neo)]
    if impact[0] != impact[1] or recovery[0] != recovery[1]:
        raise RuntimeError("SC-001 runtime smoke check found a backend difference.")
    import hashlib
    return {"canonical_file_sha256": after["dataset"]["canonical_file_sha256"],
            "recovery_policy_sha256": hashlib.sha256(policy_path.read_bytes()).hexdigest(),
            "runtime_smoke": {"scenario": "SC-001", "phase3_parity": True, "phase4_parity": True},
            "canonical_audit_before": before["result"], "canonical_audit_after": after["result"],
            "node_counts": after["dataset"]["actual_node_counts"],
            "relationship_counts": after["dataset"]["actual_relationship_counts"],
            "updated": len(first["updated"]), "unchanged": len(first["unchanged"]),
            "missing": first["missing"], "conflicting": first["conflicting"],
            "second_run_updated": len(second["updated"]), "metadata_rows_in_parity": len(graph_metadata),
            "entity_cases_in_parity": count}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    from neo4j import GraphDatabase
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env.benchmark")
    uri, user, password = connection_settings(DEFAULT_URI)
    inputs = load_inputs(ROOT / "data/builds/research_1500",
                         args.upstream or locate_csv(ROOT))
    with GraphDatabase.driver(uri, auth=(user, password), connection_timeout=5) as driver:
        driver.verify_connectivity()
        result = verify(driver, DEFAULT_DATABASE, inputs)
    rendered = json.dumps(result, indent=2) + "\n"
    if args.report:
        args.report.write_text(rendered, encoding="utf-8")
    print(rendered)
