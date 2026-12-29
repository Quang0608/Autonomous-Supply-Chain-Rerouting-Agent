"""Two-stage, call-bounded Phase 6.3C LLM + Neo4j evaluation."""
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

from maritime.agent.evidence import sha256
from maritime.agent.investigation import PLANNER_PROMPT_SHA256, PLANNER_SCHEMA_SHA256
from maritime.agent.llm import interpreter_from_environment
from maritime.agent.workflow import AgentConfig, MaritimeAgent, _open_repository
from maritime.repository import RepositoryQueryError

TOTAL_CALL_BUDGET = 160
PER_CASE_CALL_BUDGET = 12
OUTPUT_TOKEN_CAP = 1000
INPUT_TOKEN_ENVELOPE = 40000
CANARY_IDS = {"C01_simple_recovery", "C02_indirect_delay", "C03_nonobvious_alternative"}


class Budget:
    def __init__(self, path: Path, limit: int):
        self.path, self.limit, self.used = path, limit, 0

    def start(self, case_id: str, kind: str) -> int:
        if self.used >= self.limit:
            raise RuntimeError("Predeclared live verification call allocation exhausted")
        self.used += 1
        self._write({"type": "START", "ordinal": self.used, "case_id": case_id, "kind": kind,
                     "started_at": datetime.now(timezone.utc).isoformat()})
        return self.used

    def finish(self, ordinal: int, case_id: str, kind: str, started: float, result=None, error=None):
        raw = result.get("raw") if isinstance(result, dict) else None
        self._write({"type": "END", "ordinal": ordinal, "case_id": case_id, "kind": kind,
                     "duration_seconds": perf_counter() - started,
                     "actual_model": (getattr(raw, "response_metadata", {}) or {}).get("model_name"),
                     "usage_metadata": getattr(raw, "usage_metadata", None),
                     "error_type": type(error).__name__ if error else None})

    def _write(self, row):
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


class BudgetedChain:
    def __init__(self, chain, budget: Budget, case_id: str, kind: str):
        self.chain, self.budget, self.case_id, self.kind = chain, budget, case_id, kind

    def invoke(self, *args, **kwargs):
        ordinal = self.budget.start(self.case_id, self.kind)
        started = perf_counter()
        result = None
        error = None
        try:
            result = self.chain.invoke(*args, **kwargs)
            return result
        except Exception as exc:
            error = exc
            raise
        finally:
            self.budget.finish(ordinal, self.case_id, self.kind, started, result, error)


class BudgetedModel:
    def __init__(self, model, budget, case_id):
        self.model, self.budget, self.case_id = model, budget, case_id

    def with_structured_output(self, *args, **kwargs):
        return BudgetedChain(self.model.with_structured_output(*args, **kwargs), self.budget,
                             self.case_id, "STRUCTURED_PROVIDER_ATTEMPT")


def plain(value):
    return value.model_dump(mode="json") if hasattr(value, "model_dump") else value


def event_match(actual, expected):
    keys = ("type", "target_port_id", "target_service_id", "start_time", "end_time", "affected_operations", "semantics")
    if len(actual) != len(expected):
        return False
    norm = lambda x: (x or "").replace("+00:00", "Z")
    return all(all((norm(a.get(k)) == norm(e.get(k)) if k in {"start_time", "end_time"}
                    else sorted(a.get(k) or []) == sorted(e.get(k) or []) if k == "affected_operations"
                    else a.get(k) == e.get(k)) for k in keys if k in e)
               for a, e in zip(actual, expected))


def check_result(case, state, replies, fault_calls, transitions):
    checkpoint = state.checkpoint or {}
    response = plain(checkpoint.get("final_response")) or {}
    expected = case.get("final_reference") or case.get("direct_reference") or {}
    actual_events = [plain(event) for event in response.get("events", [])]
    event_ok = event_match(actual_events, expected.get("events", [])) if expected.get("events") else (
        not actual_events if case["case_id"] in {"C11_unsupported_notice"} else True)
    affected = sorted(response.get("affected_shipment_ids") or [])
    recovery = response.get("recovery", [])
    statuses = {row.get("shipment_id"): row.get("recovery_status") for row in recovery}
    expected_statuses = {row["shipment_id"]: row["recovery_status"]
                         for row in (case.get("final_reference") or case.get("direct_reference") or {}).get("recovery", [])}
    if case.get("final_reference"):
        expected_statuses = case["final_reference"].get("recovery_statuses", expected_statuses)
    impact_ok = affected == sorted(expected.get("affected_shipment_ids", []))
    recovery_ok = statuses == expected_statuses
    route_checks = [check for row in recovery for check in
                    ((row.get("selected_recommendation") or {}).get("constraint_validation") or [])]
    route_ok = all(item.get("result") == "PASS" for item in route_checks)
    trace = checkpoint.get("investigation_trace", [])
    observations = checkpoint.get("investigation_observations", [])
    executed = [row for row in trace if row.get("action") == "INVESTIGATE_KG" and row.get("observation_id")]
    execution_ids = {row.get("observation_id") for row in executed}
    observation_ids = {row.get("observation_id") for row in observations}
    evidence_ok = execution_ids == observation_ids
    allowed_refs = {ref.get("evidence_id") for ref in checkpoint.get("session_evidence_refs", [])
                    if isinstance(ref, dict) and ref.get("evidence_id")}
    allowed_refs.update(observation_ids)
    evidence_refs_ok = all(set(row.get("evidence_refs", [])) <= allowed_refs for row in trace)
    services = {row["service_id"]: row for row in json.loads((ROOT / "data/builds/research_1500/services.json").read_text(encoding="utf-8"))}
    plans = {row["shipment_id"]: row for row in json.loads((ROOT / "data/builds/research_1500/route_plans.json").read_text(encoding="utf-8"))}
    facts_grounded = True
    for observation in observations:
        facts = observation.get("facts", {})
        if observation.get("tool_name") == "inspect_connected_services":
            port_id, direction = observation.get("scope", {}).get("port_id"), observation.get("scope", {}).get("direction")
            for fact in facts if isinstance(facts, list) else []:
                canonical = services.get(fact.get("service_id"))
                if not canonical or any(canonical.get(key) != value for key, value in fact.items()
                                        if key in canonical):
                    facts_grounded = False
                if direction == "OUTBOUND" and canonical and canonical.get("origin_port_id") != port_id:
                    facts_grounded = False
                if direction == "INBOUND" and canonical and canonical.get("destination_port_id") != port_id:
                    facts_grounded = False
        elif observation.get("tool_name") == "inspect_shipment_route" and isinstance(facts, dict):
            canonical_plan = plans.get(facts.get("shipment_id"))
            expected_legs = (canonical_plan or {}).get("ordered_legs", [])
            observed_legs = facts.get("legs", [])
            facts_grounded = facts_grounded and bool(canonical_plan) and [
                (leg.get("sequence"), leg.get("service_id"), leg.get("origin_port_id"), leg.get("destination_port_id"))
                for leg in observed_legs] == [
                (leg.get("sequence"), leg.get("service_id"), leg.get("origin_port_id"), leg.get("destination_port_id"))
                for leg in expected_legs[:32]]
    require_tool = case["case_id"] in {"C03_nonobvious_alternative", "C06_missing_actual_ops_data",
                                       "C12_tool_failure_injected"}
    tool_ok = (bool(executed) if require_tool else True)
    if case["case_id"] == "C01_simple_recovery":
        tool_ok = not executed
    if case["case_id"] == "C12_tool_failure_injected":
        tool_ok = bool(fault_calls) and any(row.get("status") in {"DATABASE_FAILURE", "TOOL_FAILURE"}
                                            for row in observations)
    if case["case_id"] == "C06_missing_actual_ops_data":
        tool_ok = any(row.get("tool_name") == "inspect_connected_services" and row.get("observation_id")
                      for row in executed)
    if case["case_id"] in {"C04_deadline_accept", "C05_cost_decline", "C07_missing_disruption_fields"}:
        tool_ok = bool(replies) and tool_ok
    if case["case_id"] == "C07_missing_disruption_fields":
        tool_ok = tool_ok and bool(transitions) and transitions[0].get("status") == "WAITING_FOR_USER"
    calls = (response.get("execution") or {}).get("tool_calls", [])
    downstream_called = any(row.get("tool") in {"analyze_impact", "compute_recovery", "phase3", "phase4"}
                            for row in calls)
    if case["case_id"] == "C11_unsupported_notice":
        terminal_ok = response.get("status") == "FAILED" and not downstream_called
    elif case["case_id"] == "C10_no_impact":
        terminal_ok = response.get("status") == "COMPLETED" and not recovery and not trace
    else:
        terminal_ok = response.get("status") == "COMPLETED"
    if case["case_id"] in {"C04_deadline_accept", "C05_cost_decline"}:
        terminal_ok = terminal_ok and any(row.get("action") == "REQUEST_CLARIFICATION" and
                                          row.get("admission") == "ACCEPTED_USER_DECISION_REQUIRED" for row in trace)
    if case["case_id"] == "C04_deadline_accept":
        provenance = [plain(row) for row in checkpoint.get("field_provenance", [])]
        terminal_ok = terminal_ok and any(row.get("field") == "preferences.latest_arrival" and
                                          row.get("authorization") == "USER_EXPLICIT_CONFIRMATION" for row in provenance)
    if case["case_id"] == "C05_cost_decline":
        effective = (recovery[0].get("effective_request_constraints") or {}) if recovery else {}
        terminal_ok = terminal_ok and str(effective.get("max_additional_cost_usd")) == "0"
    if case["case_id"] == "C06_missing_actual_ops_data":
        missing = [field for observation in observations for field in observation.get("missing_fields", [])]
        terminal_ok = terminal_ok and any("schedule" in field for field in missing) and any("capacity" in field for field in missing)
    if case["case_id"] == "C07_missing_disruption_fields":
        terminal_ok = terminal_ok and len(replies) == 1
    passed = (terminal_ok and event_ok and impact_ok and recovery_ok and route_ok and evidence_ok
              and evidence_refs_ok and facts_grounded and tool_ok)
    return {"case_id": case["case_id"], "passed": passed, "final_status": response.get("status"),
            "event_match": event_ok, "affected_ids_match": impact_ok, "recovery_statuses_match": recovery_ok,
            "all_presented_routes_valid": route_ok, "tool_execution_evidence_match": evidence_ok,
            "evidence_references_current": evidence_refs_ok, "kg_facts_match_canonical_dataset": facts_grounded,
            "terminal_and_safety_check": terminal_ok,
            "required_tool_or_clarification_check": tool_ok,
            "affected_shipment_ids": affected, "recovery_statuses": statuses,
            "replies": replies, "fault_calls": fault_calls, "investigation_trace": trace,
            "observations": observations, "session_counters": state.counters,
            "pending_clarification": state.pending_clarification, "final_response": response}


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--phase", choices=("canary", "matrix"), required=True)
    parser.add_argument("--call-budget", type=int, default=TOTAL_CALL_BUDGET)
    parser.add_argument("--prior-attempts", type=int, default=0,
                        help="provider attempts already spent by preserved earlier canaries")
    args = parser.parse_args()
    if args.call_budget != TOTAL_CALL_BUDGET:
        parser.error(f"This frozen plan requires the recorded total allocation of {TOTAL_CALL_BUDGET} calls")
    if not 0 <= args.prior_attempts < TOTAL_CALL_BUDGET:
        parser.error("prior-attempts must be within the frozen total allocation")
    plan_path, output = args.plan.resolve(), args.output.resolve()
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if plan.get("planner_prompt_sha256") != PLANNER_PROMPT_SHA256 or plan.get("planner_schema_sha256") != PLANNER_SCHEMA_SHA256:
        parser.error("Frozen plan prompt/schema identity does not match the working tree")
    if args.phase == "canary":
        output.mkdir(parents=True, exist_ok=False)
        (output / "allocation.json").write_text(json.dumps({
            "suite": plan["suite"], "recorded_before_execution": True,
            "total_provider_attempt_cap": TOTAL_CALL_BUDGET,
            "case_caps": PER_CASE_CALL_BUDGET, "planned_cases": len(plan["cases"]),
            "planned_matrix_calls": PER_CASE_CALL_BUDGET * len(plan["cases"]),
            "reserved_retest_calls": TOTAL_CALL_BUDGET - PER_CASE_CALL_BUDGET * len(plan["cases"]),
            "prior_provider_attempts": args.prior_attempts,
            "remaining_provider_attempts_at_allocation": TOTAL_CALL_BUDGET - args.prior_attempts,
            "max_output_tokens_per_attempt": OUTPUT_TOKEN_CAP,
            "input_token_envelope_per_attempt": INPUT_TOKEN_ENVELOPE,
            "estimated_standard_price_ceiling_usd": 5.52,
            "pricing_snapshot": {"input_usd_per_million": 0.75, "output_usd_per_million": 4.50,
                                 "source": "https://developers.openai.com/api/docs/models/gpt-5.4-mini"},
            "sdk_retries": 0, "interpreter_attempts": 1, "model": os.getenv("AGENT_LLM_MODEL"),
            "backend": plan["neo4j_identity"], "dataset_sha256": plan["dataset_sha256"],
            "policy_sha256": plan["policy_sha256"], "plan_sha256": hashlib.sha256(plan_path.read_bytes()).hexdigest(),
            "prompt_sha256": PLANNER_PROMPT_SHA256, "schema_sha256": PLANNER_SCHEMA_SHA256,
        }, indent=2) + "\n", encoding="utf-8")
        (output / "invocation_ledger.jsonl").write_text("", encoding="utf-8")
    elif not (output / "canary_summary.json").is_file():
        parser.error("Matrix phase requires an inspected canary_summary.json in the same output directory")
    elif json.loads((output / "canary_summary.json").read_text(encoding="utf-8")).get("passed_cases") != len(CANARY_IDS):
        parser.error("Canary did not pass every predeclared safety/parity check; stop before matrix execution")
    budget = Budget(output / "invocation_ledger.jsonl", TOTAL_CALL_BUDGET)
    prior_attempts = (json.loads((output / "allocation.json").read_text(encoding="utf-8"))
                      .get("prior_provider_attempts", 0))
    budget.used = prior_attempts + sum(
        1 for line in (output / "invocation_ledger.jsonl").read_text(encoding="utf-8").splitlines()
        if json.loads(line).get("type") == "START")
    matrix = [case for case in plan["cases"] if ((case["case_id"] in CANARY_IDS) == (args.phase == "canary"))]
    os.environ["AGENT_LLM_MAX_OUTPUT_TOKENS"] = str(OUTPUT_TOKEN_CAP)
    results = []
    for case in matrix:
        model = interpreter_from_environment(max_retries=0, max_attempts=1)
        model._chain = BudgetedChain(model._chain, budget, case["case_id"], "INITIAL_OR_FOLLOWUP")
        model._model = BudgetedModel(model._model, budget, case["case_id"])
        policy_path = (plan_path.parent / f"controlled_policy_{case['case_id']}.json"
                       if case.get("controlled_fixture") else ROOT / "config/recovery_policy.json")
        policy_sha = hashlib.sha256(policy_path.read_bytes()).hexdigest()
        config = AgentConfig(dataset_dir=ROOT / "data/builds/research_1500", policy_path=policy_path,
            artifact_root=output / "evidence" / case["case_id"], backend="neo4j", execution_mode="kg_grounded",
            expected_dataset_sha256=plan["dataset_sha256"], expected_policy_sha256=policy_sha,
            max_session_model_attempts=4, max_planner_attempts=8, max_kg_investigations=4,
            max_session_tool_invocations=12)
        fault_calls = []
        def repository_factory(cfg):
            repo = _open_repository(cfg)
            if case["case_id"] == "C12_tool_failure_injected":
                def fail(*_args, **_kwargs):
                    fault_calls.append({"kind": "INJECTED_READ_FAILURE"})
                    raise RepositoryQueryError("controlled 6.3C fault", failure_kind="DATABASE_FAILURE")
                repo.get_investigation_shipment_plan = fail
                repo.get_connected_services = fail
            return repo
        agent = MaritimeAgent(config, model, repository_factory=repository_factory)
        request = {"notice": case["notice"], "preferences": case["preferences"]}
        if case.get("investigation_request"):
            request["investigation_request"] = case["investigation_request"]
        replies, transitions, started = [], [], perf_counter()
        try:
            state = agent.start_session(request)
            transitions.append({"status": state.status, "revision": state.revision,
                                "pending_clarification": state.pending_clarification})
            if case.get("resume_reply") and state.status == "WAITING_FOR_USER":
                replies.append(case["resume_reply"])
                state = agent.resume_session(state.session_id, replies[-1])
                transitions.append({"status": state.status, "revision": state.revision,
                                    "pending_clarification": state.pending_clarification})
            if case.get("accept_reply") and state.status == "WAITING_FOR_USER":
                replies.append(case["accept_reply"])
                state = agent.resume_session(state.session_id, replies[-1])
                transitions.append({"status": state.status, "revision": state.revision,
                                    "pending_clarification": state.pending_clarification})
                if state.status == "WAITING_FOR_USER":
                    replies.append(case["confirmation_reply"])
                    state = agent.resume_session(state.session_id, replies[-1])
                    transitions.append({"status": state.status, "revision": state.revision,
                                        "pending_clarification": state.pending_clarification})
            if case["case_id"] == "C05_cost_decline" and state.status == "WAITING_FOR_USER":
                replies.append("No, keep the existing limit.")
                state = agent.resume_session(state.session_id, replies[-1])
                transitions.append({"status": state.status, "revision": state.revision,
                                    "pending_clarification": state.pending_clarification})
        except Exception:
            (output / f"{case['case_id']}_exception.json").write_text(traceback.format_exc(), encoding="utf-8")
            raise
        result = check_result(case, state, replies, fault_calls, transitions)
        result["session_transitions"] = transitions
        result["end_to_end_seconds"] = perf_counter() - started
        results.append(result)
        (output / f"{case['case_id']}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps({"case_id": case["case_id"], "passed": result["passed"],
                          "status": result["final_status"], "calls_so_far": budget.used}))
    summary = {"phase": args.phase, "passed_cases": sum(row["passed"] for row in results),
               "total_cases": len(results), "provider_attempts_started": budget.used,
               "cases": [{"case_id": row["case_id"], "passed": row["passed"], "final_status": row["final_status"]}
                         for row in results]}
    name = "canary_summary.json" if args.phase == "canary" else "matrix_summary.json"
    (output / name).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return 0 if summary["passed_cases"] == summary["total_cases"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
