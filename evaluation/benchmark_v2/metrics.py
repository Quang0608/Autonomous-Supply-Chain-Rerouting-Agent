"""Framework-neutral scoring for structured observations and recorded evidence."""

from collections import Counter
from decimal import Decimal

from .normalization import COMPLETE, UNSCORABLE
from .scoring_contract import event_key, route_signature, timestamp


def affected_metrics(expected, observed):
    if expected is None or observed is None:
        reason = "No verified impact set" if expected is None else "No observed impact set"
        return {**dict.fromkeys(("tp", "fp", "fn", "precision", "recall", "f1", "exact_set_match")),
                "undefined_reasons": dict.fromkeys(("precision", "recall", "f1"), reason)}
    expected, observed = set(expected), set(observed)
    tp, fp, fn = len(expected & observed), len(observed - expected), len(expected - observed)
    denominators = {"precision": (tp, tp + fp, "No predicted positives"),
                    "recall": (tp, tp + fn, "No expected positives"),
                    "f1": (2 * tp, 2 * tp + fp + fn, "Both affected sets are empty")}
    return {"tp": tp, "fp": fp, "fn": fn, "exact_set_match": expected == observed,
            **{key: num / den if den else None for key, (num, den, _) in denominators.items()},
            "undefined_reasons": {key: reason for key, (_, den, reason) in denominators.items() if not den}}


def event_metrics(expected, observed, *, observed_required_fields=(), phase_calls=(),
                  notice_fields_unresolved=False):
    if expected["events"] is None:
        required = set(expected["unresolved_fields"])
        return {"clarification_correct": (observed == [] and required <= set(observed_required_fields)
                                          and not phase_calls),
                "missing_clarification_fields": sorted(required - set(observed_required_fields))}
    if notice_fields_unresolved:
        return {"exact_semantic_match": None, "reason": "Notice-to-fixture timing requires adjudication"}
    reference = Counter(event_key(event) for event in expected["events"])
    try:
        prediction = Counter(event_key(event) for event in observed)
    except (KeyError, TypeError, ValueError, ArithmeticError):
        return {"exact_semantic_match": False, "reason": "Malformed event"}
    return {"exact_semantic_match": reference == prediction}


def recovery_metrics(expected, observed):
    counts = {}
    skipped = []
    for shipment, behavior in expected.items():
        decision = behavior["decision"]
        if decision == UNSCORABLE:
            skipped.append(shipment)
            continue
        group = counts.setdefault(decision, {"correct": 0, "total": 0})
        group["total"] += 1
        actual = observed.get(shipment, {})
        group["correct"] += (actual.get("decision") == decision
                             and (not behavior.get("require_scope_qualification") or actual.get("scope_qualified") is True)
                             and set(behavior.get("required_operator_information", ())) <= set(actual.get("operator_information", ())))
    return {"correct": sum(group["correct"] for group in counts.values()),
            "total": sum(group["total"] for group in counts.values()), "by_decision": counts,
            "unscorable_shipments": skipped, "unexpected_shipment_ids": sorted(set(observed) - set(expected))}


def signed_deltas(validation, reference):
    return {
        "eta_seconds": (timestamp(validation["eta"]) - timestamp(reference["eta"])).total_seconds(),
        "total_cost_usd": str(Decimal(validation["total_cost_usd"]) - Decimal(reference["total_cost_usd"])),
        "additional_cost_usd": str(Decimal(validation["additional_cost_usd"]) - Decimal(reference["additional_cost_usd"])),
    }


def route_metrics(reference, observed, validate, *, completeness, top_k, expect_abstention=False):
    if top_k < 1:
        raise ValueError("top_k must be positive")
    results = [validate(route) for route in observed]
    valid = sum(row["valid"] for row in results)
    expected = [route_signature(route) for route in reference[:top_k]]
    ranked = bool(expected) and completeness == COMPLETE and top_k <= 5
    comparable = ranked and (not results or all(
        not row["valid"] or row["within_first_three_scope"] for row in results[:top_k]))
    actual = [route_signature(route) if check["valid"] else None
              for route, check in zip(observed[:top_k], results, strict=False)]
    reason = None
    if not comparable:
        if not expected:
            reason = "No ranked reference alternatives"
        elif not ranked:
            reason = "Reference search incomplete or requested K exceeds retention"
        else:
            reason = "At least one feasible proposal is outside the ranking scope"
    return {"feasible": valid, "recommended": len(observed), "invalid": len(observed) - valid,
            "feasible_rate": valid / len(observed) if observed else None,
            "correct_abstention": not observed if expect_abstention else None,
            "rank1_agreement": actual[:1] == expected[:1] if comparable else None,
            "top_k_order_agreement": actual == expected if comparable else None,
            "ranking_unscored_reason": reason,
            "requested_top_k": top_k, "reference_search_completeness": completeness,
            "rank1_deltas": signed_deltas(results[0], reference[0]) if expected and results and results[0]["valid"] else None,
            "route_validation": results}


def evidence_errors(claims, evidence):
    """Compare structured claims with evidence records selected by trace ID."""
    errors = []
    for claim in claims:
        record = evidence.get(claim["evidence_id"], {})
        if not record or any(not claim_matches(key, value, record) for key, value in claim["facts"].items()):
            errors.append({"evidence_id": claim["evidence_id"], "reason": "Unsupported or contradictory fact"})
        if claim.get("asserts_global_impossibility"):
            errors.append({"evidence_id": claim["evidence_id"], "reason": "Frozen tools give no global impossibility proof"})
    return errors


def fixed_plan_eta_agreement(expected_timing, claimed_eta, runtime_evidence_eta):
    """Score a final fixed-plan ETA only when the runtime evidence exposes one."""
    if expected_timing["status"] != "COMPLETES":
        if claimed_eta is not None:
            return {"agreement": False, "reason": "A numeric final ETA is unsupported for the interrupted fixed plan"}
        return {"agreement": None, "reason": "Final fixed-plan ETA is unresolved"}
    if runtime_evidence_eta is None:
        return {"agreement": None, "reason": "Permitted tool evidence does not expose the final fixed-plan ETA"}
    correct = all(claim_matches("final_eta", value, {"final_eta": expected_timing["final_eta"]})
                  for value in (claimed_eta, runtime_evidence_eta))
    return {"agreement": correct, "reason": None if correct else "Claim or runtime evidence differs from the verified ETA"}


def claim_matches(key, value, record):
    if key not in record:
        return False
    try:
        if key in {"eta", "hard_deadline", "final_eta", "departure_time", "arrival_time"}:
            return timestamp(value) == timestamp(record[key])
        if key.endswith("_usd") or key == "delay_hours":
            return Decimal(str(value)) == Decimal(str(record[key]))
        return value == record[key]
    except (ValueError, TypeError, ArithmeticError):
        return False
