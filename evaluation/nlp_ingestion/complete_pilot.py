"""Finish the authorized development pilot using the verified S01 captures."""
from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from .diagnostic_pair import CAPTURES as DIAGNOSTIC_CAPTURES, DIAGNOSTIC_LEDGER, PILOT_SETTINGS
from .evaluation_runner import BASELINE, LEDGER, REPO, _extract_baseline, _persist_capture, _pilot_notices

CAPTURES = REPO / "reports/nlp_ingestion_development_captures.jsonl"
ALLOCATION = LEDGER.with_name("nlp_ingestion_development_allocation.json")
BUDGET = 26
SETTINGS = {
    "temperature": 0, "timeout_seconds": 60, "max_output_tokens": 4000,
    "reasoning_effort": "none", "provider_retries": 0, "interpretation_attempts": 1,
    "external_tracing": False,
}


def read_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def preflight() -> tuple[list[dict], list[dict], str]:
    from src.maritime.agent.llm import INTERPRETATION_SCHEMA_VERSION, PROMPT_SHA256, PROMPT_VERSION

    source = subprocess.check_output(["git", "show", f"{BASELINE}:src/maritime/agent/llm.py"], cwd=REPO)
    names = {"SYSTEM_PROMPT", "PROMPT_VERSION", "INTERPRETATION_SCHEMA_VERSION"}
    baseline = {
        target.id: ast.literal_eval(node.value)
        for node in ast.parse(source.decode("utf-8")).body if isinstance(node, ast.Assign)
        for target in node.targets if isinstance(target, ast.Name) and target.id in names
    }
    protocol = {
        "original": (hashlib.sha256(baseline["SYSTEM_PROMPT"].encode("utf-8")).hexdigest(),
                     baseline["PROMPT_VERSION"], baseline["INTERPRETATION_SCHEMA_VERSION"]),
        "revised": (PROMPT_SHA256, PROMPT_VERSION, INTERPRETATION_SCHEMA_VERSION),
    }
    notices = _pilot_notices()
    expected = next(case for case in notices if case["case_id"] == "S01" and not case.get("historical"))
    rows = read_rows(DIAGNOSTIC_CAPTURES)
    if len(rows) != 2 or {row["prompt_name"] for row in rows} != set(protocol):
        raise ValueError("Expected one original and one revised diagnostic capture.")
    for row in rows:
        required = {
            **expected, "historical": False, "requested_model": PILOT_SETTINGS["AGENT_LLM_MODEL"],
            "generation_settings": SETTINGS, "provider_status": "SUCCEEDED", "parse_status": "SUCCEEDED",
        }
        required.update(zip(("prompt_sha256", "prompt_version", "schema_version"), protocol[row["prompt_name"]]))
        mismatches = [key for key, value in required.items() if row.get(key) != value]
        if mismatches:
            raise ValueError(f"S01 {row['prompt_name']} capture differs from the protocol: {', '.join(mismatches)}")
    snapshot = rows[0].get("actual_model")
    if not snapshot or snapshot != rows[1].get("actual_model"):
        raise ValueError("S01 captures lack a common provider model snapshot.")
    historical = json.loads(LEDGER.read_text(encoding="utf-8"))
    diagnostic = json.loads(DIAGNOSTIC_LEDGER.read_text(encoding="utf-8"))
    if historical["reserved_calls"] != 60 or diagnostic["reserved_calls"] != 2:
        raise ValueError("Historical or diagnostic ledger does not match the completed runs.")
    remaining = [case for case in notices if case["case_id"] != "S01"]
    if len([case for case in remaining if not case.get("historical")]) + len(remaining) != BUDGET:
        raise ValueError("Remaining cases do not match the authorized budget.")
    return remaining, rows, snapshot


def run() -> int:
    from dotenv import load_dotenv

    remaining, reuse, snapshot = preflight()
    load_dotenv(REPO / ".env")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip()
    batches = {
        "original": [case for case in remaining if not case.get("historical")],
        "revised": remaining,
    }
    prior_hashes = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in (LEDGER, DIAGNOSTIC_LEDGER)}
    with tempfile.TemporaryDirectory(prefix="nlp-development-") as temp:
        temp_path = Path(temp)
        original_root = temp_path / "source"
        original_root.mkdir()
        _extract_baseline(original_root)
        if CAPTURES.exists():
            raise FileExistsError(f"Capture file already exists: {CAPTURES}")
        with ALLOCATION.open("x", encoding="utf-8") as handle:
            json.dump({
                "created_at_utc": datetime.now(timezone.utc).isoformat(),
                "authorized_calls": BUDGET, "reserved_calls": 0, "reused_case": "S01",
                "prior_ledger_sha256": prior_hashes, "expected_model_snapshot": snapshot,
                "planned_cases": {prompt: [case["case_id"] for case in cases] for prompt, cases in batches.items()},
            }, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        for row in reuse:
            _persist_capture(CAPTURES, row)
        for prompt, cases in batches.items():
            source = temp_path / f"{prompt}.json"
            source.write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
            root = original_root if prompt == "original" else REPO
            env = {**os.environ, **PILOT_SETTINGS, "PYTHONPATH": str(root),
                   "LANGSMITH_TRACING": "false", "LANGCHAIN_TRACING_V2": "false"}
            result = subprocess.run([
                sys.executable, str(Path(__file__).with_name("baseline_capture_worker.py")),
                str(source), str(CAPTURES), str(ALLOCATION), "0", str(BUDGET), "false", prompt,
                BASELINE if prompt == "original" else revision, snapshot,
            ], cwd=root, env=env)
            if result.returncode:
                return result.returncode
    if len(read_rows(CAPTURES)) != BUDGET + len(reuse):
        raise RuntimeError("Capture count differs from the planned experiment.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute-live", action="store_true")
    parser.add_argument("--authorized-calls", type=int)
    args = parser.parse_args()
    if args.execute_live:
        if args.authorized_calls != BUDGET:
            parser.error("This allocation requires explicit authorization for up to 26 additional calls.")
        return run()
    remaining, _, snapshot = preflight()
    print(f"S01 compatibility verified. Remaining invocations: {BUDGET}. Model snapshot: {snapshot}.")
    print(f"Remaining notices: {', '.join(case['case_id'] for case in remaining)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
