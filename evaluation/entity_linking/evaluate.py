"""Evaluate structured entity mentions, with development-only threshold selection."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
from time import perf_counter
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.maritime.agent.entity_linking import EntityLinker, LinkResult
from src.maritime.repository import JsonMaritimeRepository

CASES = Path(__file__).with_name("cases.jsonl")
FREEZE = Path(__file__).with_name("freeze.json")
THRESHOLDS = (72, 78, 84, 90)
K = 5


class Baseline:
    """F2 matching rules for structured mentions, including exact route endpoints."""
    def __init__(self, ports, services):
        self.ports, self.services = ports, services

    @staticmethod
    def matches(rows, field, mention):
        text = mention.strip().casefold()
        return [row for row in rows if text in
                (row[field].casefold(), (row.get("name") or "").strip().casefold())]

    @staticmethod
    def result(rows, field):
        if len(rows) == 1:
            return LinkResult("RESOLVED", rows, rows[0][field])
        return LinkResult("AMBIGUOUS" if rows else "NOT_FOUND", rows)

    def port(self, mention, **_context):
        query = mention.strip().casefold().removeprefix("port ").strip()
        return self.result(self.matches(self.ports, "port_id", query), "port_id")

    def service(self, mention, **_context):
        query = mention.strip().casefold()
        rows = self.matches(self.services, "service_id", query.removeprefix("service ").strip())
        if not rows and " to " in query:
            origin, destination = query.split(" to ", 1)
            origins = {p["port_id"] for p in self.matches(self.ports, "port_id", origin)}
            destinations = {p["port_id"] for p in self.matches(self.ports, "port_id", destination)}
            rows = [row for row in self.services if row["origin_port_id"] in origins
                    and row["destination_port_id"] in destinations]
        return self.result(rows, "service_id")


def evaluate(linker, cases):
    rows = []
    for case in cases:
        started = perf_counter()
        result = getattr(linker, case["kind"])(**case["input"])
        elapsed_ms = (perf_counter() - started) * 1000
        field = f'{case["kind"]}_id'
        ids = [row[field] for row in result.candidates[:K]]
        expected = case["expected_ids"]
        rows.append({"case_id": case["case_id"], "expected_outcome": case["outcome"],
                     "outcome": result.outcome, "expected_ids": expected, "candidate_ids": ids,
                     "canonical_id": result.canonical_id, "reason": result.reason,
                     "correct_binding": case["outcome"] == "RESOLVED" and result.canonical_id in expected,
                     "incorrect_binding": result.canonical_id is not None and
                         (case["outcome"] != "RESOLVED" or result.canonical_id not in expected),
                     "candidate_hits": len(set(ids) & set(expected)), "latency_ms": elapsed_ms})
    def ratio(n, d):
        return [int(n), int(d)]

    bound = sum(row["canonical_id"] is not None for row in rows)
    return {
        "metrics": {
            "canonical_linking_accuracy": ratio(sum(r["correct_binding"] for r in rows),
                                               sum(r["expected_outcome"] == "RESOLVED" for r in rows)),
            "candidate_recall_at_5": ratio(sum(r["candidate_hits"] for r in rows),
                                           sum(len(r["expected_ids"]) for r in rows)),
            "incorrect_auto_binding_rate": ratio(sum(r["incorrect_binding"] for r in rows), bound),
            "ambiguity_detection_accuracy": ratio(sum(r["outcome"] == r["expected_outcome"] == "AMBIGUOUS" for r in rows),
                                                 sum(r["expected_outcome"] == "AMBIGUOUS" for r in rows)),
            "unknown_detection_accuracy": ratio(sum(r["outcome"] == r["expected_outcome"] == "NOT_FOUND" for r in rows),
                                               sum(r["expected_outcome"] == "NOT_FOUND" for r in rows)),
            "auto_resolution_coverage": ratio(bound, len(rows)),
            "median_latency_ms": median(r["latency_ms"] for r in rows),
        }, "cases": rows,
    }


def main(calibrate):
    content = CASES.read_bytes()
    cases = [json.loads(line) for line in content.splitlines()]
    dataset_hash = hashlib.sha256(content).hexdigest()
    repository = JsonMaritimeRepository(ROOT / "data/builds/research_1500")
    ports, services, metadata = (repository.get_ports(), repository.get_services(),
                                 repository.get_port_entity_metadata())
    if calibrate:
        development = [case for case in cases if case["split"] == "development"]
        measurements = {}
        for threshold in THRESHOLDS:
            metrics = evaluate(EntityLinker(ports, services, metadata, min_score=threshold), development)["metrics"]
            measurements[threshold] = {key: value for key, value in metrics.items() if key != "median_latency_ms"}
        # Maximize recall while keeping unknown entities out of clarification suggestions where possible.
        best = max(THRESHOLDS, key=lambda t: (
            sum(measurements[t][key][0] for key in ("candidate_recall_at_5", "unknown_detection_accuracy")), t))
        freeze = {"dataset_sha256": dataset_hash, "min_score": best, "candidate_limit": K,
                  "automatic_fuzzy_binding": False, "calibration": measurements}
        with FREEZE.open("x", encoding="utf8") as handle:
            handle.write(json.dumps(freeze, indent=2) + "\n")
        print(f"Frozen development threshold: {best}")
        return
    freeze = json.loads(FREEZE.read_text(encoding="utf8"))
    if freeze["dataset_sha256"] != dataset_hash:
        raise ValueError("Frozen cases have changed.")
    settings = {"min_score": freeze["min_score"], "candidate_limit": freeze["candidate_limit"]}
    configurations = {
        "baseline": Baseline(ports, services),
        "A": EntityLinker(ports, services, metadata, fuzzy=False, geography=False, **settings),
        "B": EntityLinker(ports, services, metadata, geography=False, **settings),
        "C": EntityLinker(ports, services, metadata, **settings),
    }
    result = {"freeze": freeze, "splits": {}}
    for split in ("development", "held_out"):
        subset = [case for case in cases if case["split"] == split]
        result["splits"][split] = {name: evaluate(linker, subset) for name, linker in configurations.items()}
    output = ROOT / "reports/phase6_2F3_entity_linking_results.json"
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    for split, configurations in result["splits"].items():
        for name, evaluation in configurations.items():
            print(split, name, evaluation["metrics"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calibrate", action="store_true")
    main(parser.parse_args().calibrate)
