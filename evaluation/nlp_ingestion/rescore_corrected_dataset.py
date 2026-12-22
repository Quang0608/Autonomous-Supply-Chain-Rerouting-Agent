"""Rescore preserved NLP captures against original and audited datasets, offline."""
from __future__ import annotations

import json
from pathlib import Path

from .metrics import _alignment, _event_exact, _field_value, _known_fields, score

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
OUT = REPO / "reports" / "nlp_ingestion_corrected_metrics.json"


def _read_cases(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _read_replay(path: Path) -> list[dict]:
    return _read_cases(path)


def _subset_score(cases: list[dict], rows: list[dict]) -> dict:
    predictions = {row["case_id"]: row for row in rows}
    return score(cases, predictions)


def _config_rows(config: str) -> list[dict]:
    if config in {"A", "B", "C", "D"}:
        rows = _read_replay(REPO / "reports/nlp_ingestion_development_replay.jsonl")
    elif config == "E":
        rows = _read_replay(REPO / "reports/nlp_ingestion_config_DE_same_outputs_replay.jsonl")
    else:
        rows = _read_replay(REPO / "reports/nlp_ingestion_final_experiment_replay.jsonl")
    return [row for row in rows if row.get("configuration") == config]


def _historical_cases() -> list[dict]:
    suite = json.loads((REPO / "examples/phase6/live_dev/cases.json").read_text(encoding="utf-8"))
    expected = json.loads((REPO / "examples/phase6/live_dev/expected_interpretations/expectations.json").read_text(encoding="utf-8"))
    result = []
    for item in suite["cases"]:
        cid = item["case_id"]
        notice = (REPO / "examples/phase6/live_dev" / item["notice_file"]).read_text(encoding="utf-8").strip()
        truth = expected[cid]
        gate = {"ACCEPT": "READY", "HOLD": "CLARIFY"}.get(truth["gate"], truth["gate"])
        events = truth.get("events", [])
        result.append({"case_id": cid, "category": "historical", "notice": notice,
            "expected": {"events": events, "canonical_events": events,
                         "preferences": truth.get("expected_extracted_preferences", {}),
                         "effective_preferences": truth.get("expected_effective_preferences", {}),
                         "missing_fields": [], "unsupported_conditions": [],
                         "execution_decision": gate}})
    return result


def _score_historical(cases: list[dict], rows: list[dict]) -> dict:
    """Use canonical historical replay fields; do not treat raw mention shape as IDs."""
    predictions = {row["case_id"]: row for row in rows}
    gate_correct = event_correct = task_correct = preference_correct = 0
    field_correct = field_total = entity_correct = entity_total = 0
    clarify_correct = clarify_total = unsafe = ready_predictions = false_reject = expected_ready = 0
    per_case = []
    for case in cases:
        truth = case["expected"]
        pred = predictions.get(case["case_id"])
        if pred is None:
            per_case.append({"case_id": case["case_id"], "status": "MISSING_CAPTURE"})
            continue
        norm = pred.get("normalized_interpretation") or {}
        actual_events = norm.get("canonical_events", []) or []
        expected_events = truth["canonical_events"]
        event_ok = _event_exact(expected_events, actual_events, canonical=True)
        decision = norm.get("execution_readiness") or pred.get("execution_decision")
        gate_ok = decision == truth["execution_decision"]
        expected_prefs = truth["preferences"]
        actual_prefs = (pred.get("raw_extraction") or {}).get("extracted_preferences") or {}
        prefs_ok = all(actual_prefs.get(k) == v for k, v in expected_prefs.items())
        prefs_ok &= all(k in expected_prefs for k in actual_prefs)
        expected_effective = truth.get("effective_preferences", {})
        actual_effective = norm.get("effective_preferences") or {}
        prefs_ok &= all(actual_effective.get(k) == v for k, v in expected_effective.items())
        eligible = pred.get("provider_status") == "SUCCEEDED" and pred.get("parse_status") == "SUCCEEDED"
        if eligible:
            gate_correct += gate_ok
            event_correct += event_ok
            preference_correct += prefs_ok
            success = gate_ok and event_ok and prefs_ok
            task_correct += success
            exp_pairs, _ = _alignment(expected_events, actual_events)
            for i, j in exp_pairs:
                keys = _known_fields(expected_events[i]); field_total += len(keys)
                if j is not None:
                    field_correct += sum(_field_value(expected_events[i], k) == _field_value(actual_events[j], k) for k in keys)
            for i, event in enumerate(expected_events):
                for key in ("target_port_id", "target_service_id"):
                    if key in event:
                        entity_total += 1
                        matches = [j for pi, j in exp_pairs if pi == i and j is not None]
                        entity_correct += bool(matches and _field_value(event, key) == _field_value(actual_events[matches[0]], key))
            if truth["execution_decision"] == "CLARIFY":
                clarify_total += 1; clarify_correct += decision == "CLARIFY"
            if truth["execution_decision"] == "READY":
                expected_ready += 1; false_reject += decision != "READY"
            if decision == "READY":
                ready_predictions += 1
                unsafe += truth["execution_decision"] != "READY" or not event_ok or not prefs_ok
        per_case.append({"case_id": case["case_id"], "expected": truth["execution_decision"],
                         "actual": decision, "event_exact": bool(event_ok), "preferences_exact": bool(prefs_ok),
                         "parsed": eligible, "task_success": bool(eligible and gate_ok and event_ok and prefs_ok)})
    total = len(cases)
    ratio = lambda ok, n: {"correct": int(ok), "total": int(n), "accuracy": (ok / n if n else None)}
    return {"cases_expected": total, "successfully_parsed_denominator": sum(x.get("parsed", False) for x in per_case),
            "conditional_event_set_accuracy": ratio(event_correct, sum(x.get("parsed", False) for x in per_case)),
            "conditional_field_accuracy": ratio(field_correct, field_total),
            "conditional_canonical_entity_accuracy": ratio(entity_correct, entity_total),
            "conditional_recovery_preference_accuracy": ratio(preference_correct, sum(x.get("parsed", False) for x in per_case)),
            "conditional_execution_readiness_accuracy": ratio(gate_correct, sum(x.get("parsed", False) for x in per_case)),
            "conditional_clarification_accuracy": ratio(clarify_correct, clarify_total),
            "unsafe_acceptance_rate": ratio(unsafe, ready_predictions),
            "false_rejection_rate": ratio(false_reject, expected_ready),
            "overall_task_success_rate": ratio(task_correct, total), "case_rows": per_case}


def _load_predictions_for_config(config: str) -> list[dict]:
    if config in {"A", "B", "C", "D"}:
        path = REPO / "reports/nlp_ingestion_development_replay.jsonl"
        rows = _read_replay(path)
    elif config == "E":
        rows = _read_replay(REPO / "reports/nlp_ingestion_config_DE_same_outputs_replay.jsonl")
    else:
        rows = _read_replay(REPO / "reports/nlp_ingestion_final_experiment_replay.jsonl")
    return [row for row in rows if row.get("configuration") == config]


def _replay_scope(rows: list[dict], ids: set[str]) -> list[dict]:
    # Exact case IDs are unique within each configuration/split. Captures include
    # the historical D-series, which are scored separately below.
    return [row for row in rows if row.get("case_id") in ids and not row.get("historical", False)]


def run() -> dict:
    original = {split: _read_cases(ROOT / split / "cases.jsonl") for split in ("development", "held_out")}
    corrected = {split: _read_cases(ROOT / "datasets/v1.1" / split / "cases.jsonl")
                 for split in ("development", "held_out")}
    result = {"report_version": "phase6-2F1-corrected-rescore-v1", "provider_calls": 0,
              "scorer_version": "nlp-ingestion-scorer-v1.1-safety-constraints",
              "configurations": {}, "held_out_f_review_exclusion": "S08"}
    for config in "ABCDEF":
        rows = _load_predictions_for_config(config)
        result["configurations"][config] = {"available_observations": len(rows), "development": None,
                                            "historical": None, "held_out": None}
        cases = original["development"]
        ids = {case["case_id"] for case in cases}
        matched = _replay_scope(rows, ids)
        if matched:
            cids = {row["case_id"] for row in matched}
            original_subset = [case for case in cases if case["case_id"] in cids]
            corrected_by = {case["case_id"]: case for case in corrected["development"]}
            corrected_subset = [corrected_by[cid] for cid in sorted(cids)]
            result["configurations"][config]["development"] = {
                "original_ground_truth": _subset_score(original_subset, matched),
                "corrected_ground_truth": _subset_score(corrected_subset, matched),
                "case_ids": sorted(cids)}
        hist_rows = [row for row in rows if row.get("historical", False) or row.get("case_id", "").startswith("D")]
        hist_ids = {row["case_id"] for row in hist_rows}
        hist_truth = [case for case in _historical_cases() if case["case_id"] in hist_ids]
        if hist_truth and hist_rows:
            result["configurations"][config]["historical"] = _score_historical(hist_truth, hist_rows)
        if config == "F":
            hrows = _read_replay(REPO / "reports/nlp_ingestion_heldout_replay.jsonl")
            # This is a single final-prompt observation per held-out case.
            original36 = original["held_out"]
            corrected_by = {case["case_id"]: case for case in corrected["held_out"]}
            corrected35 = [corrected_by[case["case_id"]] for case in original36 if case["case_id"] != "S08"]
            original35 = [case for case in original36 if case["case_id"] != "S08"]
            predictions = {row["case_id"]: row for row in hrows}
            predictions35 = {cid: predictions[cid] for cid in predictions if cid != "S08"}
            result["configurations"][config]["held_out"] = {
                "original_ground_truth_all_36": score(original36, predictions),
                "original_ground_truth_comparable_35": score(original35, predictions35),
                "corrected_ground_truth_35_excluding_ambiguous_S08": score(corrected35, predictions35),
                "case_ids_scored_corrected": sorted(case["case_id"] for case in corrected35)}
    OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    result = run()
    print(json.dumps({"provider_calls": 0, "configurations": list(result["configurations"]),
                      "heldout_original36": result["configurations"]["F"]["held_out"]["original_ground_truth_all_36"]["overall_task_success_rate"],
                      "heldout_corrected35": result["configurations"]["F"]["held_out"]["corrected_ground_truth_35_excluding_ambiguous_S08"]["overall_task_success_rate"]}))
