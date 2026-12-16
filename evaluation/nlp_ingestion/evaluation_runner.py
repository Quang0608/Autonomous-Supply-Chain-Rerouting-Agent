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
from datetime import datetime, timezone

try:
    from .metrics import score
except ImportError:
    from metrics import score

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
BASELINE = "dc595c0339ee58651182929837f0ebd25a4e956a"
PILOT_BUDGET = 28
LEDGER = REPO / "data/agent-runs/phase6_live_dev/live_dev_invocation_budget.json"
PILOT = ROOT / "pilot_cases.json"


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
    ledger = json.loads(LEDGER.read_text(encoding="utf-8"))
    if ledger.get("reserved_calls") != 32:
        raise ValueError("The historical invocation ledger changed; review it before capture. It must not be reset.")

    from src.maritime.agent.llm import PROMPT_VERSION, SYSTEM_PROMPT, interpreter_from_environment

    rows = _pilot_notices()
    captures = []
    # Run the original generation stack from Git history so its prompt and
    # Pydantic descriptions are captured as one controlled configuration.
    with tempfile.TemporaryDirectory(prefix="nlp-baseline-capture-") as temp:
        root=Path(temp)/"source"
        root.mkdir()
        _extract_baseline(root)
        input_path=Path(temp)/"pilot.json"
        output_path=Path(temp)/"original.jsonl"
        input_path.write_text(json.dumps(rows[:12],ensure_ascii=False),encoding="utf-8")
        ledger["reserved_calls"]+=12
        LEDGER.write_text(json.dumps(ledger,indent=2)+"\n",encoding="utf-8")
        env=os.environ.copy()
        env["PYTHONPATH"]=str(root)+os.pathsep+env.get("PYTHONPATH","")
        process=subprocess.run([sys.executable,str(Path(__file__).with_name("baseline_capture_worker.py")),
                                str(input_path),str(output_path)],cwd=root,env=env,capture_output=True,text=True)
        if process.returncode:
            raise RuntimeError(f"Baseline capture worker failed after reserving 12 calls: {process.stderr[-2000:]}")
        captures.extend(json.loads(line) for line in output_path.read_text(encoding="utf-8").splitlines() if line.strip())

    # The 12 development notices and four historical regressions are sent
    # once using the revised prompt, for 16 more calls and 28 total.
    interpreter = interpreter_from_environment(max_retries=0,max_attempts=1,
                                               system_prompt=SYSTEM_PROMPT,prompt_version=PROMPT_VERSION)
    for case in rows:
            # Reserve immediately before the provider request. A failed request
            # remains counted, so a retry cannot silently spend the same budget.
            ledger["reserved_calls"] += 1
            LEDGER.write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")
            started = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            try:
                parsed, telemetry = interpreter.interpret_with_telemetry(case["notice"])
                extraction = parsed.model_dump(mode="json")
                parse_status = "SUCCEEDED"
            except Exception as exc:
                telemetry = getattr(exc, "telemetry", {"status": "FAILED", "provider_error": type(exc).__name__,
                                                         "attempts": []})
                extraction = None
                parse_status = "FAILED" if telemetry.get("provider_error") else "FAILED"
            captures.append({
                "case_id": case["case_id"], "notice": case["notice"], "preferences": case["preferences"],
                "historical": case.get("historical", False), "prompt_name": "revised",
                "prompt_version": PROMPT_VERSION, "prompt_sha256": interpreter.prompt_sha256,
                "schema_version": telemetry.get("schema_version"), "model": interpreter.config.model,
                "generation_settings": {"temperature": interpreter.config.temperature,
                                         "max_output_tokens": interpreter.config.max_output_tokens,
                                         "reasoning_effort": interpreter.config.reasoning_effort},
                "implementation_revision": subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO,
                                                           capture_output=True, text=True, check=True).stdout.strip(),
                "captured_at_utc": started, "provider_status": telemetry.get("status"),
                "parse_status": parse_status,
                "raw_model_output": telemetry.get("attempts", [{}])[-1].get("raw_response"),
                "raw_extraction": extraction,
                "model_usage": telemetry.get("usage_metadata"),
                "latency_seconds": telemetry.get("duration_seconds"), "telemetry": telemetry,
            })
    if len(captures) != PILOT_BUDGET:
        raise AssertionError(f"Pilot made {len(captures)} outputs; expected {PILOT_BUDGET}.")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in captures), encoding="utf-8")


def _run_revised(capture_row: dict) -> dict:
    from src.maritime.agent.models import NoticeInterpretation
    from src.maritime.agent.workflow import AgentConfig, MaritimeAgent
    import src.maritime.agent.workflow as workflow

    try:
        parsed = NoticeInterpretation.model_validate(capture_row["raw_extraction"])
    except Exception as exc:
        return {"parsed_extraction": None, "normalized_interpretation": None,
                "semantic_verification": None, "canonical_events": [],
                "execution_decision": "REJECT", "parse_status": "FAILED",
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
                                 Path(temp) / "run")
            response = MaritimeAgent(config, CapturedInterpreter()).run(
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
                    "execution_nodes": [node.node for node in response.execution.nodes],
                    "implementation_revision": capture_row.get("implementation_revision")}
    finally:
        workflow._analyze_impact = original_node


def _run_baseline(capture_row: dict) -> dict:
    """Replay through the baseline Git tree in a temporary isolated source archive."""
    archive = subprocess.run(["git", "archive", BASELINE], cwd=REPO, capture_output=True, check=True).stdout
    with tempfile.TemporaryDirectory(prefix="nlp-baseline-") as temp:
        root = Path(temp)
        with tarfile.open(fileobj=__import__("io").BytesIO(archive), mode="r:") as tar:
            tar.extractall(root, filter="data")
        request_file = root / "replay_input.json"
        request_file.write_text(json.dumps(capture_row, ensure_ascii=False), encoding="utf-8")
        env = os.environ.copy()
        env["PYTHONPATH"] = str(root) + os.pathsep + env.get("PYTHONPATH", "")
        process = subprocess.run([sys.executable, str(Path(__file__).with_name("baseline_replay_worker.py")),
                                  str(request_file)], cwd=root, env=env, capture_output=True, text=True)
        if process.returncode:
            return {"parsed_extraction": None, "normalized_interpretation": None,
                    "semantic_verification": None, "canonical_events": [],
                    "execution_decision": "REJECT", "parse_status": "FAILED",
                    "replay_error": process.stderr[-2000:], "validator_revision": BASELINE}
        result = json.loads(process.stdout)
        result["validator_revision"] = BASELINE
        return result


def replay(observations_file: Path, output: Path) -> None:
    captures = [json.loads(line) for line in observations_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    seen = [(row["case_id"], row["prompt_name"]) for row in captures]
    if len(seen) != len(set(seen)):
        raise ValueError("Capture file contains duplicate case/prompt outputs.")
    results = []
    for item in captures:
        for validator_name in ("original", "revised"):
            result = (_run_baseline(item) if validator_name == "original" else _run_revised(item))
            config_name={("original","original"):"A",("revised","original"):"B",
                         ("original","revised"):"C",("revised","revised"):"D"}[
                             (item["prompt_name"],validator_name)]
            row = {**item, **result, "validator_name": validator_name,"configuration":config_name,
                   "validator_revision": BASELINE if validator_name == "original" else
                   subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO,
                                  capture_output=True, text=True, check=True).stdout.strip()}
            row["parse_status"] = result.get("parse_status", item.get("parse_status", "FAILED"))
            row["provider_status"] = item.get("provider_status", "UNKNOWN")
            row["input_tokens"] = (item.get("model_usage") or {}).get("input_tokens")
            row["output_tokens"] = (item.get("model_usage") or {}).get("output_tokens")
            results.append(row)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in results), encoding="utf-8")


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
    score_parser.add_argument("--configuration", choices=("A","B","C","D"), default="D")
    score_parser.add_argument("--pilot", action="store_true", help="Score only the 12 preselected development cases.")
    score_parser.add_argument("--replay", type=Path, required=True)
    score_parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "capture":
        capture(args.output, execute_live=args.execute_live, authorized_calls=args.authorized_calls)
    elif args.command == "replay":
        replay(args.observations, args.output)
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
