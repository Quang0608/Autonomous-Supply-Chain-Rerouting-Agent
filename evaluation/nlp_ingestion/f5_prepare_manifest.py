"""Predeclare the F5 integration matrix from existing reviewed source assets."""
import hashlib
import json
from pathlib import Path

from .evaluation_runner import REPO, load_cases
from .final_experiment_runner import _historical_inputs

OUT = REPO / "evaluation/nlp_ingestion/f5_integration_manifest_v2.json"
IDS = ("SC-001", "SC-002", "SC-004", "SC-007",
       "D01", "D02", "D03", "D04", "D06", "D07", "D09", "D10", "D11", "D12",
       "S02", "P10", "U01", "U02", "M01", "N01")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    development = {row["case_id"]: row for row in load_cases("development")}
    history_inputs = {row["case_id"]: row for row in _historical_inputs()}
    history_expectations = json.loads((REPO / "examples/phase6/live_dev/expected_interpretations/expectations.json").read_text(encoding="utf-8"))
    scenario_sources = {}
    for case_id in IDS:
        if case_id.startswith("SC-"):
            folder = REPO / "examples/phase5" / case_id
            scenario_sources[case_id] = {
                "notice": (folder / "notice.txt").read_text(encoding="utf-8").strip(),
                "scenario": json.loads((folder / "scenario.json").read_text(encoding="utf-8")),
            }
    cases = []
    for case_id in IDS:
        if case_id.startswith("SC-"):
            src = {"case_id": case_id, "notice": scenario_sources[case_id]["notice"], "preferences": {}}
            expected = {
                "execution_decision": "READY",
                "canonical_events": scenario_sources[case_id]["scenario"]["events"],
                "preferences": {},
                "expected_extracted_preferences": {},
                "expected_effective_preferences": {},
                "source_expectations": f"examples/phase5/{case_id}/scenario.json",
            }
        elif case_id.startswith("D"):
            src = history_inputs[case_id]
            truth = history_expectations[case_id]
            gate = {"ACCEPT": "READY", "HOLD": "CLARIFY"}.get(truth["gate"], truth["gate"])
            expected = {
                "execution_decision": gate,
                "canonical_events": truth.get("events", []),
                "preferences": src.get("preferences", {}),
                "expected_extracted_preferences": truth.get("expected_extracted_preferences", {}),
                "expected_effective_preferences": truth.get("expected_effective_preferences", {}),
                "source_expectations": "examples/phase6/live_dev/expected_interpretations/expectations.json",
            }
        else:
            src = development[case_id]
            expected = {
                "execution_decision": src["expected"]["execution_decision"],
                "canonical_events": src["expected"]["canonical_events"],
                "preferences": {},
                "expected_extracted_preferences": src["expected"].get("preferences", {}),
                "expected_effective_preferences": {},
                "unsupported_conditions": src["expected"].get("unsupported_conditions", []),
                "source_expectations": "evaluation/nlp_ingestion/datasets/v1.1/development/cases.jsonl",
            }
        roles = []
        if case_id in {"D01", "D07", "D08", "D12", "SC-001", "SC-002"}: roles.append("port_closure")
        if case_id in {"D02", "D04", "D06", "S02", "P10", "SC-004"}: roles.append("service_suspension")
        if case_id in {"D03", "D04", "D11", "SC-007"}: roles.append("service_delay")
        if case_id in {"D04"}: roles.append("compound_events")
        if case_id in {"D05", "D06", "D09", "M01"}: roles.append("clarification")
        if case_id in {"D10", "U01", "U02"}: roles.append("unsupported_condition")
        if case_id in {"D07", "R01"}: roles.append("recovery_preference")
        if case_id == "N01": roles.append("negated_disruption")
        cases.append({
            "case_id": case_id,
            "notice": src["notice"],
            "preferences": src.get("preferences", {}),
            "scenario_groups": roles,
            "expected": expected,
        })

    if len(cases) != 20 or len({row["case_id"] for row in cases}) != 20:
        raise ValueError("F5 matrix must contain exactly 20 unique cases.")
    manifest = {
        "manifest_version": "phase6-2F5-integration-v1",
        "status": "PREDECLARED_BEFORE_LIVE_RUN",
        "source_ground_truth_review_status": "existing F1 corrections and historical expectations; F3 independent label review remains pending",
        "planned_live_calls": 20,
        "model": "gpt-5.4-mini-2026-03-17",
        "generation_settings": {
            "temperature": 0, "max_output_tokens": 4000, "reasoning_effort": "none",
            "provider_retries": 0, "interpretation_attempts": 1, "external_tracing": False,
        },
        "operational_identity": {
            "dataset_manifest_sha256": sha(REPO / "data/builds/research_1500/dataset_manifest.json"),
            "recovery_policy_sha256": sha(REPO / "config/recovery_policy.json"),
        },
        "cases": cases,
    }
    if OUT.exists():
        raise FileExistsError(f"Refusing to overwrite {OUT}.")
    OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"manifest": str(OUT), "cases": len(cases), "calls": 20}, indent=2))


if __name__ == "__main__":
    main()
