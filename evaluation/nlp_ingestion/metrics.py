"""Offline metrics for replayed structured extraction and gate observations."""
from __future__ import annotations

from collections import defaultdict


def _ratio(numerator: int, denominator: int) -> dict:
    return {"correct": numerator, "total": denominator,
            "accuracy": numerator / denominator if denominator else None}


def score(cases: list[dict], predictions: dict[str, dict]) -> dict:
    rows = []
    by_category: dict[str, list[dict]] = defaultdict(list)
    paraphrases: dict[str, list[dict]] = defaultdict(list)
    field_correct = field_total = entity_correct = entity_total = 0
    missing_correct = missing_total = 0
    normalized_correct = normalized_total = 0
    exact_event_correct = exact_event_total = 0
    counts = defaultdict(int)
    for case in cases:
        pred = predictions.get(case["case_id"])
        if pred is None:
            counts["missing_prediction"] += 1
            continue
        expected = case["expected"]
        raw = pred.get("raw_extraction", {})
        actual_types = sorted(event.get("type") for event in raw.get("events", []) if event.get("type"))
        expected_types = sorted(expected.get("event_types", []))
        exact_events = actual_types == expected_types
        if "events" in expected:
            exact_event_total += 1
            exact_event_correct += _stable(expected["events"]) == _stable(raw.get("events", []))
        decision = pred.get("execution_decision")
        gate_correct = decision == expected["execution_decision"]
        clarification_expected = expected["execution_decision"] == "CLARIFY"
        unsupported_expected = expected["execution_decision"] == "REJECT"
        row = {"case_id":case["case_id"],"category":case["category"],
               "provider_status":pred.get("provider_status", "UNKNOWN"),
               "parse_status":pred.get("parse_status", "UNKNOWN"),
               "raw_event_exact":exact_events,"gate_correct":gate_correct,
               "false_acceptance":unsupported_expected and decision == "READY",
               "false_rejection":expected["execution_decision"] == "READY" and decision in {"REJECT","CLARIFY"},
               "clarification_correct":clarification_expected and decision == "CLARIFY",
               "unsupported_handling_correct":unsupported_expected and decision == "REJECT"}
        rows.append(row); by_category[case["category"]].append(row)
        for item in expected.get("field_values", []):
            field_total += 1
            event_rows = raw.get("events", [])
            if item.get("event_index", 0) < len(event_rows) and event_rows[item.get("event_index", 0)].get(item["field"]) == item.get("value"):
                field_correct += 1
        canonical = expected.get("canonical_entities", [])
        normalized = pred.get("normalized_interpretation", {})
        for item in canonical:
            entity_total += 1
            event_rows = normalized.get("events", [])
            if item.get("event_index", 0) < len(event_rows) and event_rows[item.get("event_index", 0)].get(item["field"]) == item.get("value"):
                entity_correct += 1
        unresolved_expected = expected.get("unresolved_codes", [])
        if unresolved_expected:
            actual_codes = {item.get("code") for item in raw.get("unresolved_fields", [])}
            missing_total += len(unresolved_expected)
            missing_correct += sum(code in actual_codes for code in unresolved_expected)
        normalized_expected = expected.get("normalized_event_types")
        if normalized_expected is not None:
            actual_normalized = sorted(event.get("type") for event in normalized.get("events", []) if event.get("type"))
            normalized_total += 1
            normalized_correct += actual_normalized == sorted(normalized_expected)
        if case.get("paraphrase_group_id"):
            paraphrases[case["paraphrase_group_id"]].append({"expected":expected_types,"actual":actual_types,
                "valid":row["provider_status"] == "SUCCEEDED" and row["parse_status"] == "SUCCEEDED"})
    evaluated = [r for r in rows if r["provider_status"] == "SUCCEEDED" and r["parse_status"] == "SUCCEEDED"]
    def n(key): return sum(bool(row[key]) for row in evaluated)
    def eligible_expected(gate):
        return sum(1 for case in cases if case["expected"]["execution_decision"] == gate
                   and predictions.get(case["case_id"], {}).get("provider_status") == "SUCCEEDED"
                   and predictions.get(case["case_id"], {}).get("parse_status") == "SUCCEEDED")
    category_metrics = {}
    for category, values in sorted(by_category.items()):
        valid = [r for r in values if r["provider_status"] == "SUCCEEDED" and r["parse_status"] == "SUCCEEDED"]
        category_metrics[category] = {"cases":len(values),"evaluated":len(valid),
            "event_type_accuracy":_ratio(sum(r["raw_event_exact"] for r in valid),len(valid)),
            "gate_accuracy":_ratio(sum(r["gate_correct"] for r in valid),len(valid))}
    consistent_groups=[items for items in paraphrases.values() if len(items)>1 and all(x["valid"] for x in items)]
    consistent=sum(len({tuple(x["actual"]) for x in items})==1 for items in consistent_groups)
    return {"cases_expected":len(cases),"predictions_received":len(predictions),
            "provider_failures":sum(p.get("provider_status") == "FAILED" for p in predictions.values()),
            "parse_failures":sum(p.get("parse_status") == "FAILED" for p in predictions.values()),
            "evaluated_denominator":len(evaluated),
            "exact_event_extraction_accuracy":_ratio(exact_event_correct,exact_event_total),
            "event_type_accuracy":_ratio(n("raw_event_exact"),len(evaluated)),
            "raw_field_accuracy":_ratio(field_correct,field_total),
            "normalized_interpretation_accuracy":_ratio(normalized_correct,normalized_total),
            "canonical_entity_accuracy":_ratio(entity_correct,entity_total),
            "missing_information_identification_accuracy":_ratio(missing_correct,missing_total),
            "downstream_execution_readiness_accuracy":_ratio(n("gate_correct"),len(evaluated)),
            "paraphrase_consistency":_ratio(consistent,len(consistent_groups)),
            "gate_accuracy":_ratio(n("gate_correct"),len(evaluated)),
            "clarification_accuracy":_ratio(n("clarification_correct"),eligible_expected("CLARIFY")),
            "false_acceptances":n("false_acceptance"),"false_rejections":n("false_rejection"),
            "unsupported_handling_accuracy":_ratio(n("unsupported_handling_correct"),eligible_expected("REJECT")),
            "mean_latency_seconds":_mean(predictions.values(),"latency_seconds"),
            "input_tokens":sum(p.get("input_tokens",0) or 0 for p in predictions.values()),
            "output_tokens":sum(p.get("output_tokens",0) or 0 for p in predictions.values()),
            "per_category":category_metrics,"case_rows":rows}


def _mean(rows, key):
    values=[row[key] for row in rows if isinstance(row.get(key),(int,float))]
    return sum(values)/len(values) if values else None


def _stable(value):
    import json
    return json.dumps(value, sort_keys=True, ensure_ascii=False)
