"""Controlled capture and reproducible offline replay for NLP ingestion."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest.mock import patch

try:
    from .metrics import score
except ImportError:
    from metrics import score

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
BASELINE = "dc595c0339ee58651182929837f0ebd25a4e956a"
LIGHTWEIGHT_VALIDATOR = "3a554478472f5468f75ebb0a7e045bffb70f7df2"
PILOT_BUDGET = 28
PILOT_START_RESERVED = 32
LEDGER = REPO / "data/agent-runs/phase6_live_dev/live_dev_invocation_budget.json"
PILOT = ROOT / "pilot_cases.json"


@contextmanager
def _ledger_lock():
    """Cross-process exclusive lock for the durable local call ledger."""
    lock_path = LEDGER.with_suffix(LEDGER.suffix + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            if not handle.read(1):
                handle.seek(0); handle.write(b"0"); handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0); msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _read_ledger() -> dict:
    return json.loads(LEDGER.read_text(encoding="utf-8"))


def _write_ledger(ledger: dict) -> None:
    temporary = LEDGER.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(ledger, handle, indent=2)
        handle.write("\n"); handle.flush(); os.fsync(handle.fileno())
    os.replace(temporary, LEDGER)


def _reserve_call() -> int:
    with _ledger_lock():
        ledger = _read_ledger()
        calls = ledger.get("reserved_calls")
        if not isinstance(calls, int) or isinstance(calls, bool) or not PILOT_START_RESERVED <= calls < PILOT_START_RESERVED + PILOT_BUDGET:
            raise ValueError("The verified invocation ledger is outside the authorized 28-call pilot budget.")
        ledger["reserved_calls"] = calls + 1
        _write_ledger(ledger)
        return calls + 1


def _persist_capture(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        handle.flush(); os.fsync(handle.fileno())


def load_cases(split: str) -> list[dict]:
    path = ROOT / split / "cases.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _original_prompt() -> tuple[str, str]:
    source = subprocess.run(["git", "show", f"{BASELINE}:src/maritime/agent/llm.py"],
                            cwd=REPO, check=True, capture_output=True, text=True).stdout
    tree = ast.parse(source)
    prompt = next(ast.literal_eval(node.value) for node in tree.body
                  if isinstance(node, ast.Assign) and any(
                      isinstance(target, ast.Name) and target.id == "SYSTEM_PROMPT" for target in node.targets))
    return prompt, hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def _extract_baseline(root: Path) -> None:
    archive=subprocess.run(["git","archive",BASELINE],cwd=REPO,capture_output=True,check=True).stdout
    with tarfile.open(fileobj=__import__("io").BytesIO(archive),mode="r:") as tar:
        tar.extractall(root,filter="data")


def _pilot_notices() -> list[dict]:
    dev = {item["case_id"]: item for item in load_cases("development")}
    chosen = json.loads(PILOT.read_text(encoding="utf-8"))["development_case_ids"]
    if len(chosen) != 12 or len(set(chosen)) != 12 or set(chosen) - set(dev):
        raise ValueError("Pilot manifest must contain 12 unique development case IDs.")
    rows = [{"case_id": case_id, "notice": dev[case_id]["notice"], "preferences": {}}
            for case_id in chosen]
    for case_id in ("D02", "D03", "D07", "D11"):
        notice_file = REPO / "examples/phase6/live_dev/notices" / f"{case_id}.txt"
        rows.append({"case_id": case_id, "notice": notice_file.read_text(encoding="utf-8").strip(),
                     "preferences": {"top_k": 3} if case_id == "D07" else {}, "historical": True})
    return rows


def capture(output: Path, *, execute_live: bool, authorized_calls: int) -> None:
    if not execute_live or authorized_calls != PILOT_BUDGET:
        raise ValueError("Live capture is locked. It requires --execute-live and explicit authorization for exactly 28 calls.")
    output = output.resolve()
    with _ledger_lock():
        ledger = _read_ledger()
        if ledger.get("reserved_calls") != PILOT_START_RESERVED:
            raise ValueError("The historical invocation ledger changed; review it before capture. It must not be reset.")
    if output.exists() and output.stat().st_size:
        raise ValueError("Capture output already contains records; choose a new output path.")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("", encoding="utf-8")

    from src.maritime.agent.llm import PROMPT_VERSION, SYSTEM_PROMPT, interpreter_from_environment
    pilot_settings={"AGENT_LLM_PROVIDER":"openai", "AGENT_LLM_MODEL":"gpt-5.4-mini",
                    "AGENT_LLM_TIMEOUT_SECONDS":"60", "AGENT_LLM_MAX_OUTPUT_TOKENS":"4000",
                    "AGENT_LLM_MAX_RETRIES":"0", "AGENT_LLM_MAX_ATTEMPTS":"1",
                    "AGENT_LLM_TEMPERATURE":"0", "AGENT_LLM_TRACING":"false"}

    rows = _pilot_notices()
    captures = []
    # Run the original generation stack from Git history so its prompt and
    # Pydantic descriptions are captured as one controlled configuration.
    with tempfile.TemporaryDirectory(prefix="nlp-baseline-capture-") as temp:
        root=Path(temp)/"source"
        root.mkdir()
        _extract_baseline(root)
        input_path=Path(temp)/"pilot.json"
        output_path=output
        input_path.write_text(json.dumps(rows[:12],ensure_ascii=False),encoding="utf-8")
        env=os.environ.copy()
        env.update({"AGENT_LLM_PROVIDER":"openai", "AGENT_LLM_MODEL":"gpt-5.4-mini",
                    "AGENT_LLM_TIMEOUT_SECONDS":"60", "AGENT_LLM_MAX_OUTPUT_TOKENS":"4000",
                    "AGENT_LLM_MAX_RETRIES":"0", "AGENT_LLM_MAX_ATTEMPTS":"1",
                    "AGENT_LLM_TEMPERATURE":"0", "AGENT_LLM_TRACING":"false"})
        env["PYTHONPATH"]=str(root)+os.pathsep+env.get("PYTHONPATH","")
        process=subprocess.run([sys.executable,str(Path(__file__).with_name("baseline_capture_worker.py")),
                                str(input_path),str(output_path),str(LEDGER)],cwd=root,env=env,capture_output=True,text=True)
        if output_path.exists():
            captures.extend(json.loads(line) for line in output_path.read_text(encoding="utf-8").splitlines() if line.strip())
        if process.returncode:
            raise RuntimeError(f"Baseline capture worker failed; completed responses are persisted in {output}: {process.stderr[-2000:]}")

    # The 12 development notices and four historical regressions are sent
    # once using the revised prompt, for 16 more calls and 28 total.
    with patch.dict(os.environ,pilot_settings):
        interpreter = interpreter_from_environment(max_retries=0,max_attempts=1,
                                                   system_prompt=SYSTEM_PROMPT,prompt_version=PROMPT_VERSION)
    for case in rows:
        _reserve_call()
        started = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        try:
            parsed, telemetry = interpreter.interpret_with_telemetry(case["notice"])
            extraction = parsed.model_dump(mode="json")
            parse_status = "SUCCEEDED"
        except Exception as exc:
            telemetry = getattr(exc, "telemetry", {"status": "FAILED", "provider_error": type(exc).__name__,
                                                     "attempts": []})
            extraction = None
            last_attempt=(telemetry.get("attempts") or [{}])[-1]
            parse_status=("PROVIDER_FAILED" if last_attempt.get("provider_error") or telemetry.get("provider_error")
                          else "STRUCTURED_PARSE_FAILED")
        row = {
                "case_id": case["case_id"], "notice": case["notice"], "preferences": case["preferences"],
                "historical": case.get("historical", False), "prompt_name": "revised",
                "prompt_version": PROMPT_VERSION, "prompt_sha256": interpreter.prompt_sha256,
                "schema_version": telemetry.get("schema_version"),
                "model": telemetry.get("actual_model") or interpreter.config.model,
                "actual_model": telemetry.get("actual_model"),
                "requested_model": interpreter.config.model,
                "generation_settings": {"temperature": interpreter.config.temperature,
                                         "timeout_seconds": interpreter.config.timeout_seconds,
                                         "max_output_tokens": interpreter.config.max_output_tokens,
                                         "reasoning_effort": (interpreter.config.reasoning_effort or
                                             ("none" if interpreter.config.model.casefold().startswith("gpt-5.4") else None)),
                                         "provider_retries": interpreter.config.max_retries,
                                         "interpretation_attempts": interpreter.config.max_attempts,
                                         "external_tracing": interpreter.config.tracing},
                "implementation_revision": subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO,
                                                           capture_output=True, text=True, check=True).stdout.strip(),
                "captured_at_utc": started,
                "provider_status": "FAILED" if telemetry.get("provider_error") else "SUCCEEDED",
                "parse_status": parse_status,
                "raw_model_output": telemetry.get("attempts", [{}])[-1].get("raw_response"),
                "raw_extraction": extraction,
                "model_usage": telemetry.get("usage_metadata"),
                "latency_seconds": telemetry.get("duration_seconds"), "telemetry": telemetry,
        }
        _persist_capture(output,row)
        captures.append(row)
    if len(captures) != PILOT_BUDGET:
        raise AssertionError(f"Pilot made {len(captures)} outputs; expected {PILOT_BUDGET}.")


def _run_revised(capture_row: dict, *, backend='json', repository_factory=None) -> dict:
    from src.maritime.agent.models import NoticeInterpretation
    from src.maritime.agent.workflow import AgentConfig, MaritimeAgent
    import src.maritime.agent.workflow as workflow

    try:
        parsed = NoticeInterpretation.model_validate(capture_row["raw_extraction"])
    except Exception as exc:
        return {"parsed_extraction": None, "normalized_interpretation": None,
                "semantic_verification": None, "canonical_events": [],
                "execution_decision": "REJECT", "parse_status": "FAILED",
                "semantic_validation_status": "NOT_RUN",
                "replay_error": type(exc).__name__}

    class CapturedInterpreter:
        identity = "OfflineCaptureReplay/v1"
        mode = "LLM_STRUCTURED_OUTPUT"
        def interpret(self, _notice): return parsed

    def stop_before_engine(state, runtime):
        return runtime.context.enter("analyze_impact")
    stop_before_engine.__name__ = "_analyze_impact"
    original_node = workflow._analyze_impact
    workflow._analyze_impact = stop_before_engine
    try:
        with tempfile.TemporaryDirectory(prefix="nlp-replay-") as temp:
            config = AgentConfig(REPO / "data/builds/research_1500", REPO / "config/recovery_policy.json",
                                 Path(temp) / "run", backend=backend)
            options = {"repository_factory": repository_factory} if repository_factory else {}
            response = MaritimeAgent(config, CapturedInterpreter(), **options).run(
                {"notice": capture_row["notice"], "preferences": capture_row.get("preferences", {})})
            norm_ref=next((ref for ref in response.evidence_refs
                           if ref.relative_path=="normalized_interpretation.json" and ref.tool=="validation"),None)
            if norm_ref is None:
                raise RuntimeError("Ingestion did not persist normalized interpretation evidence.")
            normalized=json.loads((Path(temp)/"run"/response.execution.run_id/
                                   norm_ref.relative_path).read_text(encoding="utf-8"))
            decision = ("READY" if response.status == "COMPLETED" and
                        any(node.node == "analyze_impact" for node in response.execution.nodes)
                        else "CLARIFY" if response.status == "CLARIFICATION_REQUIRED" else "REJECT")
            return {"parsed_extraction": parsed.model_dump(mode="json"),
                    "normalized_interpretation": normalized,
                    "semantic_verification": normalized["semantic_verification"],
                    "canonical_events": normalized["canonical_events"], "execution_decision": decision,
                    "parse_status": "SUCCEEDED", "execution_status": response.status,
                    "semantic_validation_status": {"COMPLETED":"PASSED",
                        "CLARIFICATION_REQUIRED":"CLARIFICATION_REQUIRED","FAILED":"REJECTED"}.get(response.status,"NOT_RUN"),
                    "execution_nodes": [node.node for node in response.execution.nodes],
                    "execution_errors": [error.model_dump(mode="json") for error in response.errors],
                    "implementation_revision": capture_row.get("implementation_revision")}
    finally:
        workflow._analyze_impact = original_node


def _run_revision(capture_row: dict, revision: str) -> dict:
    """Replay through a historical Git tree in a temporary isolated source archive."""
    archive = subprocess.run(["git", "archive", revision], cwd=REPO, capture_output=True, check=True).stdout
    with tempfile.TemporaryDirectory(prefix="nlp-baseline-") as temp:
        root = Path(temp)
        with tarfile.open(fileobj=__import__("io").BytesIO(archive), mode="r:") as tar:
            tar.extractall(root, filter="data")
        request_file = root / "replay_input.json"
        request_file.write_text(json.dumps(capture_row, ensure_ascii=False), encoding="utf-8")
        env = os.environ.copy()
        env["PYTHONPATH"] = str(root) + os.pathsep + env.get("PYTHONPATH", "")
        process = subprocess.run([sys.executable, str(Path(__file__).with_name("baseline_replay_worker.py")),
                                  str(request_file), str(REPO / "data/builds/research_1500"),
                                  str(REPO / "config/recovery_policy.json")],
                                 cwd=root, env=env, capture_output=True, text=True)
        if process.returncode:
            return {"parsed_extraction": None, "normalized_interpretation": None,
                    "semantic_verification": None, "canonical_events": [],
                    "execution_decision": "REJECT", "parse_status": "FAILED",
                    "replay_error": process.stderr[-2000:], "validator_revision": BASELINE}
        result = json.loads(process.stdout)
        result["validator_revision"] = revision
        return result


def _run_baseline(capture_row: dict) -> dict:
    return _run_revision(capture_row, BASELINE)


def _run_lightweight(capture_row: dict) -> dict:
    return _run_revision(capture_row, LIGHTWEIGHT_VALIDATOR)


def replay(observations_file: Path, output: Path) -> None:
    captures = [json.loads(line) for line in observations_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    seen = [(row["case_id"], row["prompt_name"]) for row in captures]
    if len(seen) != len(set(seen)):
        raise ValueError("Capture file contains duplicate case/prompt outputs.")
    results = []
    for item in captures:
        if item.get("prompt_name") == "original":
            validator_runs = (("original", "A", _run_baseline), ("lightweight", "C", _run_lightweight))
        elif item.get("prompt_name") == "revised":
            validator_runs = (("original", "B", _run_baseline), ("lightweight", "D", _run_lightweight),
                              ("simplified", "E", _run_revised))
        elif item.get("prompt_name") in {"final", "held_out"}:
            validator_runs = (("simplified", "F", _run_revised),)
        else:
            raise ValueError(f"Unknown prompt label: {item.get('prompt_name')}")
        for validator_name, config_name, runner in validator_runs:
            if item.get("parse_status") != "SUCCEEDED" or item.get("raw_extraction") is None:
                result = {"parsed_extraction": None, "normalized_interpretation": None,
                          "semantic_verification": None, "canonical_events": [],
                          "execution_decision": "REJECT", "parse_status": item.get("parse_status", "FAILED"),
                          "semantic_validation_status": "NOT_RUN",
                          "replay_error": "No valid structured extraction was captured."}
            else:
                result = runner(item)
            row = {**item, **result, "validator_name": validator_name,"configuration":config_name,
                   "validator_revision": BASELINE if validator_name == "original" else
                   LIGHTWEIGHT_VALIDATOR if validator_name == "lightweight" else
                   subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO,
                                  capture_output=True, text=True, check=True).stdout.strip()}
            if item.get("provider_status") == "FAILED":
                row["parse_status"] = item.get("parse_status", "PROVIDER_FAILED")
            else:
                row["parse_status"] = result.get("parse_status", item.get("parse_status", "FAILED"))
            row["provider_status"] = item.get("provider_status", "UNKNOWN")
            row["semantic_validation_status"] = result.get("semantic_validation_status", "NOT_RUN")
            row["input_tokens"] = (item.get("model_usage") or {}).get("input_tokens")
            row["output_tokens"] = (item.get("model_usage") or {}).get("output_tokens")
            results.append(row)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in results), encoding="utf-8")


def score_historical(replay_file: Path, output: Path) -> dict:
    """Score D02/D03/D07/D11 separately from the development dataset."""
    expectations_path = REPO / "examples/phase6/live_dev/expected_interpretations/expectations.json"
    expectations = json.loads(expectations_path.read_text(encoding="utf-8"))
    observations = [json.loads(line) for line in replay_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    revised = {item["case_id"]: item for item in observations
               if item.get("prompt_name") == "revised" and item.get("validator_name") == "revised"}
    case_rows=[]
    for case_id in ("D02", "D03", "D07", "D11"):
        expected=expectations[case_id]
        prediction=revised.get(case_id)
        if prediction is None:
            case_rows.append({"case_id":case_id,"passed":False,"status":"MISSING_RETEST"})
            continue
        normalized=prediction.get("normalized_interpretation") or {}
        events=normalized.get("canonical_events",normalized.get("events",[])) or []
        gate=normalized.get("execution_readiness") or prediction.get("execution_decision")
        expected_gate="READY" if expected["gate"]=="ACCEPT" else expected["gate"]
        try:
            from .metrics import _event_exact
        except ImportError:
            from metrics import _event_exact
        events_match=_event_exact(expected["events"],events,canonical=True)
        prefs_expected=expected.get("expected_extracted_preferences",{})
        prefs_actual=(prediction.get("raw_extraction") or {}).get("extracted_preferences") or {}
        prefs_match=all(prefs_actual.get(k)==v for k,v in prefs_expected.items())
        passed=(prediction.get("provider_status")=="SUCCEEDED"
                and prediction.get("parse_status")=="SUCCEEDED"
                and gate==expected_gate and events_match and prefs_match)
        case_rows.append({"case_id":case_id,"passed":bool(passed),"expected_gate":expected_gate,
                          "actual_gate":gate,"events_match":events_match,"preferences_match":prefs_match,
                          "provider_status":prediction.get("provider_status"),
                          "parse_status":prediction.get("parse_status"),
                          "execution_decision":prediction.get("execution_decision")})
    result={"suite":"phase6-historical-ingestion-regressions-v1","split":"historical_regressions",
            "method":"captured output replay; no provider calls","cases_expected":4,
            "cases_passed":sum(row["passed"] for row in case_rows),"cases":case_rows}
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return result


def score_historical_final(replay_file: Path, output: Path) -> dict:
    """Score all D01-D12 final-prompt observations separately from development."""
    expectations = json.loads((REPO / "examples/phase6/live_dev/expected_interpretations/expectations.json").read_text(encoding="utf-8"))
    observations = [json.loads(line) for line in replay_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    selected = {row["case_id"]: row for row in observations
                if row.get("configuration") == "F" and row.get("prompt_name") == "final"}
    rows = []
    for case_id in (f"D{index:02d}" for index in range(1, 13)):
        expected = expectations[case_id]
        pred = selected.get(case_id)
        if pred is None:
            rows.append({"case_id": case_id, "passed": False, "status": "MISSING_REPLAY"})
            continue
        normalized = pred.get("normalized_interpretation") or {}
        actual_events = normalized.get("canonical_events", []) or []
        expected_gate = {"ACCEPT": "READY", "HOLD": "CLARIFY"}.get(expected["gate"], expected["gate"])
        try:
            from .metrics import _event_exact
        except ImportError:
            from metrics import _event_exact
        events_match = _event_exact(expected.get("events", []), actual_events, canonical=True)
        effective_expected = expected.get("expected_effective_preferences", {})
        effective_actual = normalized.get("effective_preferences", {})
        preferences_match = all(effective_actual.get(key) == value for key, value in effective_expected.items())
        gate_match = normalized.get("execution_readiness", pred.get("execution_decision")) == expected_gate
        passed = bool(pred.get("provider_status") == "SUCCEEDED"
                      and pred.get("parse_status") == "SUCCEEDED" and gate_match
                      and events_match and preferences_match)
        errors = pred.get("execution_errors") or []
        rows.append({"case_id": case_id, "passed": passed, "expected_gate": expected_gate,
                     "actual_gate": normalized.get("execution_readiness", pred.get("execution_decision")),
                     "gate_match": gate_match, "canonical_events_match": events_match,
                     "effective_preferences_match": preferences_match,
                     "provider_status": pred.get("provider_status"), "parse_status": pred.get("parse_status"),
                     "failure_stage": (errors[0].get("stage") if errors else
                         "structured_parse" if pred.get("parse_status") != "SUCCEEDED" else None),
                     "failure_code": (errors[0].get("code") if errors else None)})
    result = {"suite": "phase6-historical-ingestion-final-v1", "prompt_version": "final",
              "method": "captured output replay; no provider calls", "cases_expected": 12,
              "cases_passed": sum(bool(row.get("passed")) for row in rows),
              "gate_accuracy": {"correct": sum(bool(row.get("gate_match")) for row in rows), "total": 12},
              "canonical_event_accuracy": {"correct": sum(bool(row.get("canonical_events_match")) for row in rows), "total": 12},
              "critical_cases": {case: next(row for row in rows if row["case_id"] == case)
                                 for case in ("D02", "D03", "D07", "D09", "D11", "D12")},
              "cases": rows}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    capture_parser = sub.add_parser("capture", help="Live capture; requires explicit authorization.")
    capture_parser.add_argument("--output", type=Path, required=True)
    capture_parser.add_argument("--execute-live", action="store_true")
    capture_parser.add_argument("--authorized-calls", type=int, default=0)
    replay_parser = sub.add_parser("replay", help="Replay each capture through both historical validators.")
    replay_parser.add_argument("--observations", type=Path, required=True)
    replay_parser.add_argument("--output", type=Path, required=True)
    score_parser = sub.add_parser("score", help="Score a selected development/held-out split.")
    score_parser.add_argument("--split", choices=("development", "held_out"), required=True)
    score_parser.add_argument("--configuration", choices=("A","B","C","D","E","F"), default="F")
    score_parser.add_argument("--pilot", action="store_true", help="Score only the 12 preselected development cases.")
    score_parser.add_argument("--replay", type=Path, required=True)
    score_parser.add_argument("--output", type=Path, required=True)
    historical_parser=sub.add_parser("score-historical",help="Score the four historical regressions separately.")
    historical_parser.add_argument("--replay",type=Path,required=True)
    historical_parser.add_argument("--output",type=Path,required=True)
    final_historical_parser=sub.add_parser("score-historical-final",help="Score all 12 final historical regressions.")
    final_historical_parser.add_argument("--replay",type=Path,required=True)
    final_historical_parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    if args.command == "capture":
        capture(args.output, execute_live=args.execute_live, authorized_calls=args.authorized_calls)
    elif args.command == "replay":
        replay(args.observations, args.output)
    elif args.command == "score-historical":
        score_historical(args.replay,args.output)
    elif args.command == "score-historical-final":
        score_historical_final(args.replay,args.output)
    else:
        cases = load_cases(args.split)
        if args.pilot:
            if args.split != "development":
                raise ValueError("The pilot is restricted to development cases.")
            pilot_ids=set(json.loads(PILOT.read_text(encoding="utf-8"))["development_case_ids"])
            cases=[case for case in cases if case["case_id"] in pilot_ids]
        observations = [json.loads(line) for line in args.replay.read_text(encoding="utf-8").splitlines() if line.strip()]
        allowed_ids={case["case_id"] for case in cases}
        scored = [item for item in observations
                  if item.get("configuration", "D") == args.configuration and item.get("case_id") in allowed_ids]
        predictions = {item["case_id"]: item for item in scored}
        if len(predictions) != len(scored):
            raise ValueError("Replay contains duplicate revised-validator case IDs.")
        result = {"suite": "phase6-natural-language-ingestion-v1", "split": args.split,
                  "configuration":args.configuration,
                  "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
                  "method": "captured output replay; no provider calls", "metrics": score(cases, predictions)}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
