"""Record a human adjudication against explicit artifact identities."""
import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evaluation.benchmark_v2.artifacts import (BENCHMARK, HISTORICAL, SCENARIOS, guard_mutation,
                                               read, verify_frozen_inputs, write_json)
from evaluation.benchmark_v2.historical_reconciliation import reconcile
from evaluation.benchmark_v2.normalization import UNSCORABLE
from evaluation.benchmark_v2.scoring_contract import candidate, expected_behavior, observations, review_pins


def approve_blockers(folder, model, behavior):
    issues = list(model["review"]["unresolved_issues"])
    if model["scenario_id"] in HISTORICAL:
        issues.extend(reconcile(folder, model)["unresolved_issues"])
    if any(label["decision"] == UNSCORABLE for label in behavior["shipments"].values()):
        issues.append("The scenario contains unresolved shipment decisions.")
    return issues


def approval_errors(folder, review):
    if review["status"] != "APPROVED":
        return [f"Explicit approval required (current disposition {review['status']})"]
    errors = []
    if not all(isinstance(review.get(key), str) and review[key].strip()
               for key in ("reviewer", "justification", "reviewed_at")):
        errors.append("Review identity, justification and timestamp are required")
    else:
        try:
            reviewed = datetime.fromisoformat(review["reviewed_at"])
            if reviewed.utcoffset() is None:
                errors.append("Review timestamp requires a timezone")
        except ValueError:
            errors.append("Invalid review timestamp")
    if review.get("approval_authorized") is not True:
        errors.append("Explicit approval authorization is absent")
    for key, value in review_pins(folder).items():
        if review.get(key) != value:
            errors.append(f"Approval hash mismatch: {key}")
    return errors


def record_decision(root, scenario_id, decision, reviewer, justification, *,
                    authorize_approval=False, reviewed_reference_sha256=None):
    guard_mutation(root)
    verify_frozen_inputs()
    if scenario_id not in SCENARIOS or decision not in {"APPROVED", "NEEDS_CORRECTION", "INCONCLUSIVE"}:
        raise ValueError("Unknown scenario or disposition")
    reviewer, justification = reviewer.strip(), justification.strip()
    if not reviewer or not justification:
        raise ValueError("Reviewer identity and justification are required")
    if decision == "APPROVED" and not authorize_approval:
        raise ValueError("APPROVED requires explicit --authorize-approval")
    folder = root / "scenarios" / scenario_id
    lock = folder / ".adjudication.lock"
    with lock.open("x", encoding="utf-8"):
        pass
    try:
        guard_mutation(root)
        model = candidate(folder)
        pins = review_pins(folder)
        if decision == "APPROVED":
            if reviewed_reference_sha256 != pins["reference_sha256"]:
                raise ValueError("APPROVED requires the exact reviewed --reference-sha256")
            behavior = expected_behavior(model, observations(folder, model))
            issues = approve_blockers(folder, model, behavior)
            if issues:
                raise ValueError("Resolve critical findings before approval. " + " ".join(issues))
        record = {"status": decision, "reviewer": reviewer, "justification": justification,
                  "reviewed_at": datetime.now(timezone.utc).isoformat(), **pins,
                  "approval_authorized": decision == "APPROVED"}
        path = folder / "metadata.json"
        metadata = read(path)
        history = metadata.setdefault("review_history", [metadata["reviewer_decision"]])
        history.append(record)
        metadata["reviewer_decision"] = record
        metadata["verification_status"] = decision
        write_json(path, metadata)
        return record
    finally:
        lock.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=SCENARIOS)
    parser.add_argument("decision", choices=("APPROVED", "NEEDS_CORRECTION", "INCONCLUSIVE"))
    parser.add_argument("--reviewer", required=True)
    parser.add_argument("--justification", required=True)
    parser.add_argument("--authorize-approval", action="store_true")
    parser.add_argument("--reference-sha256")
    args = parser.parse_args()
    try:
        record_decision(BENCHMARK, args.scenario, args.decision, args.reviewer, args.justification,
                        authorize_approval=args.authorize_approval,
                        reviewed_reference_sha256=args.reference_sha256)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(f"Recorded explicit review for {args.scenario}. Regenerate the review summaries with build_reports.")


if __name__ == "__main__":
    main()
