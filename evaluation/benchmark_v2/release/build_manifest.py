"""Build or verify a dry-run benchmark manifest. This command never freezes a release."""
import argparse
import subprocess
from pathlib import Path

from ..adjudicate import approval_errors, approve_blockers
from ..artifacts import (BENCHMARK, DATASET_SHA, POLICY_SHA, ROOT, SCENARIOS, identity,
                         read, sha, verify_frozen_inputs, write_json)
from ..build_reports import production_scores
from ..route_validation import RouteValidator
from ..scoring_contract import (VERSION, candidate, expected_behavior, observations,
                                search_scope, verification_policy_hash)


def build_manifest(root=BENCHMARK):
    verify_frozen_inputs()
    stage = root / "scenarios"
    actual = {folder.name for folder in stage.iterdir() if folder.is_dir()}
    if actual != set(SCENARIOS):
        raise ValueError(f"Incorrect scenario set, missing {sorted(set(SCENARIOS) - actual)}, extra {sorted(actual - set(SCENARIOS))}")
    scenarios, blockers = {}, {}
    validator = RouteValidator()
    for sid in SCENARIOS:
        folder = stage / sid
        if (folder / ".adjudication.lock").exists():
            raise ValueError(f"{sid}: adjudication is in progress")
        model = candidate(folder)
        observed = observations(folder, model)
        behavior = expected_behavior(model, observed)
        scores = production_scores(model, observed, behavior, validator)
        errors = approval_errors(folder, model["review"]) + approve_blockers(folder, model, behavior)
        if model["review"]["status"] == "APPROVED" and (
                not model["review"]["history"] or model["review"]["history"][-1] != {
                    key: value for key, value in model["review"].items() if key not in {"history", "unresolved_issues"}
                }):
            errors.append("Approval audit history does not match the recorded decision")
        impact_metrics = scores["affected"]
        if model["hidden_event"]["events"] is not None and impact_metrics["exact_set_match"] is not True:
            errors.append("Independent and observed affected membership differ")
        if any(result["invalid"] for result in scores["routes"]):
            errors.append("Independent replay found an invalid checkpoint route")
        if any(result["rank1_agreement"] is False or result["top_k_order_agreement"] is False
               for result in scores["routes"]):
            errors.append("Independent and production finite-scope ranking differ")
        if scores["impact_causes"] and any(not comparison["exact"] for comparison in scores["impact_causes"].values()):
            errors.append("Independent and observed leg-level cause evidence differs")
        impacts = {row["shipment_id"]: row for row in model["independent_impact"]["affected_shipments"]}
        for ref in model["independent_recovery"]["shipments"]:
            ship = ref["shipment_id"]
            for routes in ref.get("routes_by_objective", {}).values():
                for route in routes:
                    check = validator(ship, ref, impacts[ship], model["hidden_event"]["events"], route)
                    if not check["valid"] or not check["within_first_three_scope"]:
                        raise ValueError(f"{sid}/{ship}: independent route fails replay or declared search scope")
        diagnostics = {}
        if sid == "SC-005":
            diagnostics = {path.relative_to(root).as_posix(): sha(path)
                           for path in sorted((root / "diagnostics/sc005").glob("*")) if path.is_file()}
            required = {"analysis_report.md", "baseline.json", "per_shipment_analysis.json", "recommendation.json", "replacement_proposal.md"}
            if not required <= {Path(path).name for path in diagnostics}:
                raise ValueError("SC-005 diagnostic evidence is incomplete")
        if errors:
            blockers[sid] = errors
        scenarios[sid] = {
            "hashes": {key: value for key, value in model["input"].items() if key.endswith("_sha256")},
            "structured_event_reference_sha256": identity(model["hidden_event"]),
            "expected_behavior_sha256": identity(behavior),
            "independent_impact_method": model["independent_impact"]["method"],
            "metadata_sha256": sha(folder / "metadata.json"),
            "production_evidence_sha256": {path.relative_to(folder).as_posix(): sha(path) for path in
                                           [folder / "comparison.json", *sorted((folder / "production").glob("*.json"))]},
            "supplementary_evidence_sha256": diagnostics,
            "human_review": model["review"],
        }
        if diagnostics:
            scenarios[sid]["supplementary_evidence_usage"] = "EVALUATOR_RESEARCH_ONLY"
            scenarios[sid]["adjudication_recommendation"] = behavior["adjudication_recommendation"]
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    documents = ("reports/scoring_contract.md", "AGENT_OUTPUT_CONTRACT.md")
    payload = {"manifest_schema_version": 1, "kind": "STAGING_ONLY", "proposed_version": "v2.0",
               "dataset_manifest_sha256": DATASET_SHA, "recovery_policy_sha256": POLICY_SHA,
               "scoring_specification_version": VERSION, "verification_policy_sha256": verification_policy_hash(),
               "scoring_documents_sha256": {name: sha(BENCHMARK / name) for name in documents},
               "search_scope": search_scope(), "reference_engine_version": "independent-reference-v1+fixed-timetable-v2",
               "reference_engine_sha256": sha(BENCHMARK / "reference_engine/independent_reference.py"),
               "workspace_head_commit": commit,
               "scenario_ids": list(SCENARIOS), "scenarios": scenarios, "freeze_eligible": not blockers,
               "freeze_blockers": blockers}
    return {**payload, "manifest_sha256": identity(payload)}


def verify_manifest(manifest, root=BENCHMARK, *, require_freeze_eligible=False):
    supplied = dict(manifest)
    expected = supplied.pop("manifest_sha256", None)
    if expected != identity(supplied):
        raise ValueError("Staging manifest identity mismatch")
    current = build_manifest(root)
    recorded_commit = supplied.get("workspace_head_commit")
    if (not isinstance(recorded_commit, str) or not recorded_commit
            or subprocess.run(["git", "cat-file", "-e", f"{recorded_commit}^{{commit}}"],
                              cwd=ROOT, capture_output=True).returncode != 0):
        raise ValueError("Staging manifest reference-generation commit is unavailable")
    # This field records which source tree generated the historical references.
    # Later agent commits do not rewrite that provenance. All other content and
    # reference identities must still agree with the current frozen artifacts.
    comparable_supplied = {key: value for key, value in supplied.items() if key != "workspace_head_commit"}
    comparable_current = {key: value for key, value in current.items()
                          if key not in {"manifest_sha256", "workspace_head_commit"}}
    if comparable_current != comparable_supplied:
        raise ValueError("Staging manifest differs from current candidate artifacts or policy")
    if require_freeze_eligible and not current["freeze_eligible"]:
        raise ValueError(f"Freeze gate rejected {len(current['freeze_blockers'])} scenarios")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--stage", type=Path)
    target.add_argument("--verify", type=Path)
    parser.add_argument("--require-freeze-eligible", action="store_true")
    args = parser.parse_args()
    try:
        if args.stage:
            path = args.stage.resolve()
            protected = [BENCHMARK / "releases", BENCHMARK / "scenarios", BENCHMARK / "diagnostics"]
            if any(path.is_relative_to(folder) for folder in protected) or path.name == "manifest.json":
                raise ValueError("Use a separate staging filename, such as reports/staging_manifest.json")
            if path.exists() and read(path).get("kind") != "STAGING_ONLY":
                raise ValueError("Staging output collides with an existing artifact")
            manifest = build_manifest()
            if args.require_freeze_eligible and not manifest["freeze_eligible"]:
                raise ValueError(f"Freeze gate rejected {len(manifest['freeze_blockers'])} scenarios")
            write_json(path, manifest)
        else:
            manifest = verify_manifest(read(args.verify), require_freeze_eligible=args.require_freeze_eligible)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(f"Verified staging identity {manifest['manifest_sha256']}. Freeze eligible: {manifest['freeze_eligible']}.")


if __name__ == "__main__":
    main()
