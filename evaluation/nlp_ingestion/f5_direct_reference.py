"""Run the predeclared canonical expectations directly through Phase 3/4 on Neo4j."""
import hashlib
import json
from pathlib import Path

from dotenv import load_dotenv

from .evaluation_runner import REPO
from src.maritime.agent.models import CanonicalEvent, ValidatedScenario
from src.maritime.phase3 import analyze
from src.maritime.phase4 import policy_at, recover_ranked
from src.maritime.recovery_preferences import RecoveryPreferences
from src.maritime.repository import open_maritime_repository

MANIFEST = REPO / "evaluation/nlp_ingestion/f5_integration_manifest_v2.json"
OUT = REPO / "reports/phase6_2F5_direct_reference_v2.jsonl"


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _scenario(case_id, rows):
    events = []
    for index, row in enumerate(rows, 1):
        data = {key: value for key, value in row.items()
                if key in {"type", "start_time", "end_time", "target_port_id", "target_service_id",
                           "affected_operations", "semantics", "delay_hours"}}
        data["event_id"] = f"F5-{case_id}-event-{index:02d}"
        if data.get("affected_operations") is not None:
            data["affected_operations"] = tuple(data["affected_operations"])
        events.append(CanonicalEvent.model_validate(data))
    return ValidatedScenario(scenario_id=f"phase6-f5-{case_id}", events=tuple(events))


def main():
    load_dotenv(REPO / ".env.benchmark", override=False)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if OUT.exists():
        raise FileExistsError(f"Refusing to overwrite {OUT}.")
    expected_identity = manifest["operational_identity"]
    dataset = REPO / "data/builds/research_1500"
    policy_path = REPO / "config/recovery_policy.json"
    if _sha(dataset / "dataset_manifest.json") != expected_identity["dataset_manifest_sha256"]:
        raise RuntimeError("Canonical dataset manifest changed after F5 manifest creation.")
    if _sha(policy_path) != expected_identity["recovery_policy_sha256"]:
        raise RuntimeError("Recovery policy changed after F5 manifest creation.")
    repository = open_maritime_repository("neo4j", dataset)
    json_repository = open_maritime_repository("json", dataset)
    policy = policy_at(policy_path)
    try:
        if repository.get_port_entity_metadata() != json_repository.get_port_entity_metadata():
            raise RuntimeError("Neo4j and JSON entity metadata differ.")
        for case in manifest["cases"]:
            expected = case["expected"]
            row = {"case_id": case["case_id"], "expected_gate": expected["execution_decision"],
                   "canonical_events": expected["canonical_events"], "direct_reference": None}
            if expected["execution_decision"] == "READY":
                scenario = _scenario(case["case_id"], expected["canonical_events"])
                event, impacts, no_recovery, report = analyze(
                    dataset, scenario.phase3_payload(), repository=repository, investigation="full")
                impact_ids = sorted(item["shipment_id"] for item in impacts)
                reference = {
                    "scenario": event,
                    "affected_shipment_ids": impact_ids,
                    "phase3_summary": report["summary"],
                    "phase3_no_recovery_status_counts": {},
                    "phase4_executed": bool(impact_ids),
                    "phase4_recovery_status_by_shipment": {},
                    "phase4_selected_routes_by_shipment": {},
                    "all_returned_alternatives_passed_constraints": True,
                }
                for item in no_recovery:
                    key = item.get("status", "UNKNOWN")
                    reference["phase3_no_recovery_status_counts"][key] = reference["phase3_no_recovery_status_counts"].get(key, 0) + 1
                if impact_ids:
                    preferences = RecoveryPreferences.from_mapping(case.get("preferences", {}))
                    recovery = recover_ranked(dataset, scenario.phase3_payload(), policy,
                                              preferences=preferences, repository=repository)
                    ranked = recovery["ranked_recovery"]["results"]
                    for item in ranked:
                        sid = item["shipment_id"]
                        reference["phase4_recovery_status_by_shipment"][sid] = item["recovery_status"]
                        reference["phase4_selected_routes_by_shipment"][sid] = [
                            alt.get("alternative_id") for alt in item.get("ranked_alternatives", [])]
                        reference["all_returned_alternatives_passed_constraints"] &= all(
                            check.get("result") == "PASS"
                            for alt in item.get("ranked_alternatives", [])
                            for check in alt.get("constraint_validation", []))
                row["direct_reference"] = reference
            with OUT.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
                handle.flush()
                import os
                os.fsync(handle.fileno())
            ref = row["direct_reference"]
            print(case["case_id"], "DIRECT", expected["execution_decision"],
                  (len(ref["affected_shipment_ids"]) if ref else 0),
                  ("phase4" if ref and ref["phase4_executed"] else "no_phase4"), flush=True)
    finally:
        repository.close()
        json_repository.close()


if __name__ == "__main__":
    main()
