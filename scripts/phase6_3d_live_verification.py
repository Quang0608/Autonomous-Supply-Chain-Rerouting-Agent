"""Run the frozen controlled Phase 6.3D search expansion trials against real OpenAI and Neo4j."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from time import perf_counter
import traceback

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", override=False)
load_dotenv(ROOT / ".env.benchmark", override=True)
sys.path.insert(0, str(ROOT / "src"))

from maritime.agent.llm import interpreter_from_environment
from maritime.agent.workflow import AgentConfig, MaritimeAgent

DATASET = ROOT / "data/builds/research_1500"
PLAN_DEFAULT = ROOT / "data/agent-runs/phase6_3d_live_search_cap_20261230T034500Z"
NOTICE = ("Service SVC-5c819508b9dd64 is delayed by 48 hours for departures "
          "from 2025-07-09T00:00:00Z until 2025-07-11T00:00:00Z.")
MAX_ATTEMPTS_PER_TRIAL = 9
MAX_TOTAL_ATTEMPTS = 27
INPUT_RATE_PER_M = 0.75
OUTPUT_RATE_PER_M = 4.50


class CallBudget:
    def __init__(self, path: Path, cap: int):
        self.path, self.cap, self.used = path, cap, 0
        self.per_trial: dict[str, int] = {}

    def start(self, trial_id: str, kind: str) -> tuple[int, float]:
        n = self.per_trial.get(trial_id, 0) + 1
        if self.used >= self.cap or n > MAX_ATTEMPTS_PER_TRIAL:
            raise RuntimeError("Predeclared Phase 6.3D provider-attempt budget exhausted")
        self.used += 1
        self.per_trial[trial_id] = n
        ordinal = self.used
        self.write({"type": "START", "ordinal": ordinal, "trial_id": trial_id,
                    "trial_ordinal": n, "kind": kind,
                    "started_at_utc": datetime.now(timezone.utc).isoformat()})
        return ordinal, perf_counter()

    def finish(self, ordinal: int, trial_id: str, kind: str, started: float,
               result=None, error: Exception | None = None):
        raw = result.get("raw") if isinstance(result, dict) else None
        metadata = getattr(raw, "usage_metadata", None) or {}
        response_metadata = getattr(raw, "response_metadata", {}) or {}
        self.write({"type": "END", "ordinal": ordinal, "trial_id": trial_id, "kind": kind,
                    "duration_seconds": perf_counter() - started,
                    "actual_model": response_metadata.get("model_name"),
                    "provider_request_id": response_metadata.get("request_id"),
                    "usage_metadata": metadata,
                    "error_type": type(error).__name__ if error else None})

    def write(self, row: dict):
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


class BudgetedChain:
    def __init__(self, chain, budget: CallBudget, trial_id: str, kind: str):
        self.chain, self.budget, self.trial_id, self.kind = chain, budget, trial_id, kind

    def invoke(self, *args, **kwargs):
        ordinal, started = self.budget.start(self.trial_id, self.kind)
        result = None
        error = None
        try:
            result = self.chain.invoke(*args, **kwargs)
            return result
        except Exception as exc:
            error = exc
            raise
        finally:
            self.budget.finish(ordinal, self.trial_id, self.kind, started, result, error)


class BudgetedModel:
    def __init__(self, model, budget: CallBudget, trial_id: str):
        self.model, self.budget, self.trial_id = model, budget, trial_id

    def with_structured_output(self, *args, **kwargs):
        chain = self.model.with_structured_output(*args, **kwargs)
        return BudgetedChain(chain, self.budget, self.trial_id, "PLANNER")


class BudgetedInterpreter:
    def __init__(self, interpreter, budget: CallBudget, trial_id: str):
        self.interpreter = interpreter
        self.config = interpreter.config
        self.identity = interpreter.identity
        self.mode = interpreter.mode
        self.last_call = interpreter.last_call
        self._model = BudgetedModel(interpreter._model, budget, trial_id)
        self._chain = BudgetedChain(interpreter._chain, budget, trial_id, "EXTRACTION")

    def __getattr__(self, name):
        return getattr(self.interpreter, name)

    def interpret_with_telemetry(self, notice: str):
        # Preserve the interpreter's real validation and telemetry path while wrapping the actual call.
        original_chain = self.interpreter._chain
        self.interpreter._chain = self._chain
        try:
            result = self.interpreter.interpret_with_telemetry(notice)
            self.last_call = self.interpreter.last_call
            return result
        finally:
            self.interpreter._chain = original_chain

    def interpret(self, notice: str):
        return self.interpret_with_telemetry(notice)[0]


def _usage(row: dict) -> tuple[int, int]:
    usage = row.get("usage_metadata") or {}
    return int(usage.get("input_tokens", 0) or 0), int(usage.get("output_tokens", 0) or 0)


def _grade(response: dict, trace: dict, references: dict) -> dict:
    expected_base = references["DEFAULT_CONTROLLED"]
    expected_final = references["EXTENDED_BOUNDED"]
    affected_ok = sorted(response.get("affected_shipment_ids") or []) == expected_final["affected_shipment_ids"]
    observed_statuses = {row["shipment_id"]: row["recovery_status"] for row in response.get("recovery", [])
                         if row["shipment_id"] in set(expected_final["affected_shipment_ids"])}
    expected_statuses = {row["shipment_id"]: row["recovery_status"] for row in expected_final["outcomes"]}
    statuses_ok = observed_statuses == expected_statuses
    initial_phase4_refs = {row["evidence_id"] for row in response.get("evidence_refs", [])
                           if row.get("relative_path") == "phase4/output.json"}
    decisions = trace.get("decision_trace", [])
    expansions = [row for row in decisions if row.get("action") == "EXPAND_SEARCH"]
    expansion_ok = (len(expansions) == 1
                    and expansions[0].get("admission") == "ACCEPTED_EVIDENCE_BOUND_SEARCH_LIMIT"
                    and bool(initial_phase4_refs & set(expansions[0].get("evidence_refs", [])))
                    and expansions[0].get("profile") == "EXTENDED_BOUNDED"
                    and expansions[0].get("result_evidence_id"))
    route_checks_ok = True
    for row in response.get("recovery", []):
        if row.get("recovery_status") != "RECOVERED":
            continue
        selected = row.get("selected_recommendation") or {}
        checks = selected.get("constraint_validation") or []
        rank_checks = (row.get("runtime_validation") or {}).get("rank_checks") or []
        if not checks or not rank_checks or any(c.get("result") != "PASS" for c in [*checks, *rank_checks]):
            route_checks_ok = False
    return {"status_completed": response.get("status") == "COMPLETED",
            "impact_ids_match": affected_ok, "final_statuses_match_extended_reference": statuses_ok,
            "evidence_bound_expansion": expansion_ok, "all_presented_recovered_routes_validate": route_checks_ok,
            "initial_reference_statuses": {row["shipment_id"]: row["recovery_status"]
                                            for row in expected_base["outcomes"]},
            "observed_statuses": observed_statuses,
            "ready_controlled_trial": all((response.get("status") == "COMPLETED", affected_ok,
                                            statuses_ok, expansion_ok, route_checks_ok))}


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Make real OpenAI and Neo4j calls")
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--call-budget", type=int, default=MAX_TOTAL_ATTEMPTS)
    parser.add_argument("--plan-dir", type=Path, default=PLAN_DEFAULT)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.execute:
        parser.error("Pass --execute to run the predeclared real-model controlled trials")
    if not 1 <= args.trials <= 3 or not args.trials <= args.call_budget <= MAX_TOTAL_ATTEMPTS:
        parser.error("Use 1-3 trials and a total attempt cap from trial count through 27")
    plan_dir = args.plan_dir.resolve()
    plan_path, reference_path = plan_dir / "predeclared_plan.json", plan_dir / "direct_references.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    references = json.loads(reference_path.read_text(encoding="utf-8"))
    if not plan.get("frozen_before_live_calls") or hashlib.sha256(reference_path.read_bytes()).hexdigest() != plan["references_sha256"]:
        parser.error("The predeclared plan or deterministic reference hash is invalid")
    if not (DATASET / "dataset_manifest.json").exists():
        parser.error("The canonical research_1500 dataset is unavailable")
    output = (args.output or plan_dir / "live_trials").resolve()
    output.mkdir(parents=True, exist_ok=False)
    allocation = {"suite": "phase6_3d_controlled_search_expansion_v1",
                  "recorded_before_execution": True, "planned_trials": args.trials,
                  "total_attempt_cap": args.call_budget, "per_trial_attempt_cap": MAX_ATTEMPTS_PER_TRIAL,
                  "sdk_retries": 0, "model": os.getenv("AGENT_LLM_MODEL", "gpt-5.4-mini"),
                  "backend": "Neo4j", "plan_sha256": hashlib.sha256(plan_path.read_bytes()).hexdigest(),
                  "references_sha256": plan["references_sha256"],
                  "dataset_manifest_sha256": plan["dataset_manifest_sha256"],
                  "canonical_policy_sha256": plan["canonical_policy_sha256"]}
    (output / "allocation.json").write_text(json.dumps(allocation, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    ledger = output / "invocation_ledger.jsonl"
    budget = CallBudget(ledger, args.call_budget)
    results = []
    for index in range(args.trials):
        trial_id = f"D-SEARCH-CONTROLLED-R{index + 1:02d}"
        trial_dir = output / f"trial-{index + 1:02d}"
        trial_dir.mkdir()
        interpreter = BudgetedInterpreter(interpreter_from_environment(max_retries=0, max_attempts=1), budget, trial_id)
        config = AgentConfig(dataset_dir=DATASET, policy_path=plan_dir / "policy_override.json",
                             artifact_root=trial_dir, backend="neo4j", execution_mode="adaptive",
                             neo4j_uri=os.getenv("NEO4J_BENCHMARK_URI", "bolt://127.0.0.1:7688"),
                             neo4j_database=os.getenv("NEO4J_DATABASE", "neo4j"),
                             expected_dataset_sha256=plan["dataset_manifest_sha256"], max_planner_attempts=8)
        started = perf_counter()
        error = None
        try:
            response_obj = MaritimeAgent(config, interpreter).run({"notice": NOTICE})
            response = response_obj.model_dump(mode="json")
            trace_ref = next((row for row in response.get("evidence_refs", [])
                              if row.get("relative_path") == "investigation/post-recovery-trace.json"), None)
            trace = json.loads((trial_dir / response["execution"]["run_id"] / trace_ref["relative_path"]).read_text(encoding="utf-8")) if trace_ref else {}
            grade = _grade(response, trace, references)
            result = {"trial_id": trial_id, "grade": grade, "elapsed_seconds": perf_counter() - started,
                      "run_id": response["execution"]["run_id"], "response": response, "trace": trace}
            results.append(result)
            (trial_dir / "trial_result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            provider_failed = bool((response.get("execution", {}).get("model_call") or {}).get("provider_error")) or any(
                row.get("provider_error") for row in response.get("execution", {}).get("engine_executions", {}).get("kg_planner", []))
            if provider_failed:
                break
        except Exception as exc:
            error = {"trial_id": trial_id, "error_type": type(exc).__name__, "message": str(exc),
                     "elapsed_seconds": perf_counter() - started, "traceback": traceback.format_exc()}
            (trial_dir / "trial_error.json").write_text(json.dumps(error, indent=2) + "\n", encoding="utf-8")
            results.append(error)
            # Do not continue after a provider/network/auth failure.
            if type(exc).__name__ in {"OpenAIConnectionError", "APIConnectionError", "AuthenticationError",
                                      "ServiceUnavailable", "Neo4jError"}:
                break
    entries = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
    total_input = total_output = provider_latency = 0.0
    actual_models = set()
    for row in entries:
        if row.get("type") != "END":
            continue
        inc, out = _usage(row)
        total_input += inc
        total_output += out
        provider_latency += float(row.get("duration_seconds", 0) or 0)
        if row.get("actual_model"):
            actual_models.add(row["actual_model"])
    summary = {"suite": allocation["suite"], "attempts": budget.used, "trials_requested": args.trials,
               "trials_completed": len(results), "passed": sum(bool(x.get("grade", {}).get("ready_controlled_trial")) for x in results),
               "actual_models": sorted(actual_models), "input_tokens": int(total_input), "output_tokens": int(total_output),
               "total_tokens": int(total_input + total_output), "provider_latency_seconds": provider_latency,
               "estimated_cost_usd": total_input * INPUT_RATE_PER_M / 1_000_000 + total_output * OUTPUT_RATE_PER_M / 1_000_000,
               "results": [{k: v for k, v in x.items() if k not in {"response", "trace", "traceback"}} for x in results]}
    (output / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary["passed"] == args.trials else 1


if __name__ == "__main__":
    raise SystemExit(main())
