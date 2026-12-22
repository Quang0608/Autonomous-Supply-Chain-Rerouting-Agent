"""Stage 6.2-F4 non-holdout capture. Gold data stays in the local evaluator."""
import hashlib
import json
from pathlib import Path
from statistics import mean, median, quantiles
import os

from .evaluation_runner import REPO, _run_revised
from .final_experiment_runner import _historical_inputs, capture_one, _write_json_atomic, _allocation_lock
from .rescore_corrected_dataset import _historical_cases, _score_historical
from .metrics import score
from src.maritime.agent.llm import (LLMConfig, LangChainNoticeInterpreter, PROMPT_VERSION,
    PROMPT_SHA256, PROVIDER_SCHEMA_SHA256, INTERPRETATION_SCHEMA_VERSION)

REPORTS = REPO / "reports"
CAPTURES = REPORTS / "phase6_2F4_captures.jsonl"
LEDGER = REPO / "data/agent-runs/phase6_live_dev/nlp_ingestion_f4_allocation.json"
DATASET = REPO / "evaluation/nlp_ingestion/datasets/v1.1"
DIAGNOSTICS = {"T03", "T05", "R06", "S05", "U04"}
MODEL = "gpt-5.4-mini-2026-03-17"
SETTINGS = {"temperature": 0, "max_output_tokens": 4000, "reasoning_effort": "none",
            "provider_retries": 0, "interpretation_attempts": 1, "external_tracing": False}


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()] if path.exists() else []


def cases():
    manifest = json.loads((DATASET / "manifest.json").read_text(encoding="utf8"))
    for entry in manifest["outputs"].values():
        if hashlib.sha256((DATASET / entry["path"]).read_bytes()).hexdigest() != entry["sha256"]:
            raise ValueError("Corrected dataset hash mismatch.")
    groups = {"development": rows(DATASET / "development/cases.jsonl"),
              "historical": _historical_cases(),
              "diagnostic": [r for r in rows(DATASET / "held_out/cases.jsonl") if r["case_id"] in DIAGNOSTICS]}
    if [len(v) for v in groups.values()] != [24, 12, 5]:
        raise ValueError("Unexpected F4 case membership.")
    return groups


def capture():
    from dotenv import load_dotenv
    load_dotenv(REPO / ".env")
    historical = {r["case_id"]: r for r in _historical_inputs()}
    inputs = {r["case_id"]: historical.get(r["case_id"], {"notice": r["notice"]})
              for bucket in cases().values() for r in bucket}
    prior = {r["case_id"]: r for path in REPORTS.glob("nlp_ingestion_f2*jsonl") for r in rows(path)
             if r.get("prompt_sha256") == PROMPT_SHA256 and r.get("schema_sha256") == PROVIDER_SCHEMA_SHA256
             and r.get("schema_version") == INTERPRETATION_SCHEMA_VERSION and r.get("actual_model") == MODEL
             and r.get("generation_settings") == SETTINGS and r.get("parse_status") == "SUCCEEDED"
             and r["case_id"] in inputs and r["notice"] == inputs[r["case_id"]]["notice"]
             and r.get("preferences", {}) == inputs[r["case_id"]].get("preferences", {})}
    plan = [key for key in inputs if key not in prior]
    with _allocation_lock(LEDGER):
        if not LEDGER.exists():
            _write_json_atomic(LEDGER, {"authorized_calls": len(plan), "reserved_calls": 0,
                "plan": plan, "reused": sorted(prior), "prompt_sha256": PROMPT_SHA256})
    ledger = json.loads(LEDGER.read_text(encoding="utf8"))
    if ledger["plan"] != plan or ledger["prompt_sha256"] != PROMPT_SHA256:
        raise ValueError("F4 allocation does not match the capture plan.")
    already = rows(CAPTURES)
    if ledger.get("in_flight") or ledger["reserved_calls"] != len(already):
        raise ValueError("An interrupted reservation needs reconciliation.")
    if any(r["provider_status"] != "SUCCEEDED" for r in already):
        raise ValueError("A prior provider failure requires investigation before capture can resume.")
    config = LLMConfig(model=MODEL, temperature=0, max_output_tokens=4000, reasoning_effort="none",
                       max_retries=0, max_attempts=1, tracing=False)
    interpreter = LangChainNoticeInterpreter(config)
    for key in plan[len(already):]:
        row = capture_one({"case_id": key, "prompt_name": "f4_integrated"}, inputs[key], interpreter,
                           allocation=LEDGER, output=CAPTURES, prompt_version=PROMPT_VERSION,
                           schema_version=INTERPRETATION_SCHEMA_VERSION, schema_sha256=PROVIDER_SCHEMA_SHA256)
        print(key, row["provider_status"], row["parse_status"], flush=True)
        if row["provider_status"] != "SUCCEEDED" or row["actual_model"] != MODEL:
            break

def _comparable(prediction):
    norm = prediction.get("normalized_interpretation") or {}
    return {
        "gate": prediction["execution_decision"], "links": norm.get("entity_links", []),
        "events": [{k: v for k, v in row.items() if k != "event_id"} for row in norm.get("events", [])],
        "unresolved": norm.get("unresolved_fields", []),
        "unsupported": norm.get("unsupported_conditions", []),
        "preferences": norm.get("effective_preferences", {}),
    }


def _scoring_projection(row):
    """Project v4 quantity and objective fields to the published scorer's schema."""
    from copy import deepcopy
    from datetime import datetime, timedelta, timezone
    raw = deepcopy(row["raw_extraction"])
    factors = {"MINUTES": 1 / 60, "HOURS": 1, "DAYS": 24}
    for event in raw["events"]:
        for field in ("duration", "delay"):
            components = event.get(f"{field}_components") or []
            value, unit = event.get(f"{field}_value"), event.get(f"{field}_unit")
            if components and value is None and unit is None:
                event[f"{field}_hours"] = sum(p["value"] * factors[p["unit"]] for p in components)
            elif value is not None and unit in factors and not components:
                event[f"{field}_hours"] = value * factors[unit]
        if event.get("start_time") and event.get("end_time") is None and event.get("duration_hours") is not None:
            try:
                start = datetime.fromisoformat(event["start_time"].replace("Z", "+00:00"))
                if start.utcoffset() is not None:
                    event["end_time"] = (start + timedelta(hours=event["duration_hours"])).astimezone(
                        timezone.utc).isoformat().replace("+00:00", "Z")
            except (ValueError, OverflowError):
                pass
    objectives = set(raw.get("requested_objectives", []))
    if len(objectives) == 1:
        raw["extracted_preferences"]["objective"] = objectives.pop()
    return raw


def _stage_scores(cases_by_id, predictions):
    from .metrics import _alignment, _field_value
    results = {}
    for key, pred in predictions.items():
        if pred["parse_status"] != "SUCCEEDED":
            continue
        expected = cases_by_id[key]["expected"]["canonical_events"]
        actual = pred["normalized_interpretation"]["events"]
        raw = pred["raw_extraction"]["events"]
        numeric, temporal, binding = [0, 0], [0, 0], [0, 0]
        pairs, _ = _alignment(expected, actual)
        for i, j in pairs:
            for field, group in (("delay_hours", numeric), ("start_time", temporal), ("end_time", temporal)):
                if field in expected[i]:
                    group[1] += 1
                    group[0] += j is not None and _field_value(actual[j], field) == _field_value(expected[i], field)
        links = pred["normalized_interpretation"].get("entity_links", [])
        for link in links:
            if link["outcome"] != "RESOLVED":
                continue
            index = link["event_index"]
            gold = next((expected[i].get(link["field"]) for i, j in pairs if j == index), None)
            if gold is not None:
                binding[1] += 1
                binding[0] += gold != link["canonical_id"]
        results[key] = {"numerical_conversion": numeric, "temporal_normalization": temporal,
                        "incorrect_bindings_with_canonical_gold": binding,
                        "extracted_event_count": len(raw), "entity_links": links}
    return results


def evaluate(*, candidate=False, replay_existing=False):
    from dotenv import load_dotenv
    from src.maritime.repository import open_maritime_repository
    from .final_experiment_runner import _append_durable
    from .metrics import _ratio
    load_dotenv(REPO / ".env.benchmark")
    groups = cases()
    lookup = {r["case_id"]: r for bucket in groups.values() for r in bucket}
    ledger = json.loads(LEDGER.read_text(encoding="utf8"))
    reused = {r["case_id"]: r for path in REPORTS.glob("nlp_ingestion_f2*jsonl") for r in rows(path)
              if r["case_id"] in ledger["reused"] and r.get("prompt_sha256") == PROMPT_SHA256
              and r.get("schema_sha256") == PROVIDER_SCHEMA_SHA256}
    fresh = rows(REPORTS / "phase6_2F4_candidate_captures.jsonl") if candidate else rows(CAPTURES)
    if candidate:
        planned = {row["case_id"] for row in fresh}
        groups = {split: [case for case in group if case["case_id"] in planned] for split, group in groups.items()}
        reused = {}
    captures = [*fresh, *reused.values()]
    predictions = {}
    deltas = []
    prefix = "phase6_2F4_candidate" if candidate else "phase6_2F4"
    replay_log = REPORTS / f"{prefix}_replay.jsonl"
    if replay_log.exists() and not replay_existing:
        raise ValueError("Replay evidence already exists; use replay_existing to rescore it.")
    saved = {row["case_id"]: row for row in rows(replay_log)} if replay_existing else {}
    if replay_existing and set(saved) != {row["case_id"] for row in captures}:
        raise ValueError("Replay and capture coverage differ.")

    class BorrowedRepository:
        def __init__(self, repository):
            self.repository = repository
        def __getattr__(self, key):
            return getattr(self.repository, key)
        def close(self):
            pass

    data = REPO / "data/builds/research_1500"
    neo = None if replay_existing else open_maritime_repository("neo4j", data)
    local = None if replay_existing else open_maritime_repository("json", data)
    try:
        if neo is not None and neo.get_port_entity_metadata() != local.get_port_entity_metadata():
            raise RuntimeError("Live F3 metadata differs from JSON.")
        for row in captures:
            key = row["case_id"]
            if row["parse_status"] == "SUCCEEDED":
                if replay_existing:
                    graph, offline = saved[key]["neo4j"], saved[key]["json"]
                else:
                    graph = _run_revised(row, backend="neo4j", repository_factory=lambda _: BorrowedRepository(neo))
                    offline = _run_revised(row, repository_factory=lambda _: BorrowedRepository(local))
                if _comparable(graph) != _comparable(offline):
                    deltas.append(key)
                for replay in (graph, offline):
                    downstream = "analyze_impact" in replay["execution_nodes"]
                    if downstream != (replay["execution_decision"] == "READY"):
                        raise RuntimeError(f"Inconsistent readiness boundary: {key}")
                pred = {**row, **graph, "raw_extraction": _scoring_projection(row)}
            else:
                graph = offline = None
                pred = {**row, "execution_decision": None}
            if not replay_existing:
                _append_durable(replay_log, {"case_id": key, "neo4j": graph, "json": offline})
            predictions[key] = pred
            print(key, pred["execution_decision"], flush=True)
    finally:
        if neo is not None:
            neo.close()
        if local is not None:
            local.close()
    stage_rows = _stage_scores(lookup, predictions)
    result = {"json_neo4j_differences": deltas, "splits": {}, "stage_rows": stage_rows}
    for split, bucket in groups.items():
        subset = {r["case_id"]: predictions[r["case_id"]] for r in bucket if r["case_id"] in predictions}
        scored = (_score_historical(bucket, list(subset.values())) if split == "historical" else score(bucket, subset))
        for case in scored.get("case_rows", []):
            row = subset.get(case["case_id"])
            if not row:
                cause = "missing capture"
            elif row["provider_status"] != "SUCCEEDED":
                cause = "provider or infrastructure"
            elif row["parse_status"] != "SUCCEEDED":
                cause = "structured parsing"
            elif case.get("task_success"):
                cause = None
            elif case.get("harmless_entity_mention_difference") and case.get("normalized_interpretation_exact"):
                cause = "equivalent mention wording"
            elif case.get("entity_resolution_failure") and case.get("entity_correct", 0) < case.get("entity_total", 0):
                cause = "entity linking"
            elif case.get("raw_event_exact") and not case.get("normalized_event_exact"):
                cause = "deterministic normalization"
            elif not case.get("unsupported_correct", True):
                cause = "LLM extraction of unsupported conditions"
            elif not case.get("gate_correct", True) and case.get("raw_event_exact"):
                cause = "execution readiness"
            else:
                cause = "inspect extraction and expected-answer detail"
            case["primary_review_category"] = cause
        scored["stage_metrics"] = {}
        for metric in ("numerical_conversion", "temporal_normalization", "incorrect_bindings_with_canonical_gold"):
            values = [stage_rows[key][metric] for key in subset if key in stage_rows]
            scored["stage_metrics"][metric] = _ratio(sum(v[0] for v in values), sum(v[1] for v in values))
        result["splits"][split] = scored
    latencies = [r["latency_seconds"] for r in fresh if r.get("latency_seconds") is not None]
    result["usage"] = {"fresh_calls": len(fresh), "reused": sorted(reused),
        "provider_failures": sum(r["provider_status"] != "SUCCEEDED" for r in fresh),
        "parse_failures": sum(r["provider_status"] == "SUCCEEDED" and r["parse_status"] != "SUCCEEDED" for r in fresh),
        **{field: sum((r.get("model_usage") or {}).get(field, 0) for r in fresh)
           for field in ("input_tokens", "output_tokens", "total_tokens")},
        "mean_seconds": mean(latencies) if latencies else None,
        "median_seconds": median(latencies) if latencies else None,
        "p95_seconds": quantiles(latencies, n=100, method="inclusive")[94] if len(latencies) > 1 else None}
    _write_json_atomic(REPORTS / f"{prefix}_results.json", result)
