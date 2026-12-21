"""Runs in the baseline source archive to preserve its prompt and schema."""
from __future__ import annotations
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from src.maritime.agent.llm import (INTERPRETATION_SCHEMA_VERSION, PROMPT_SHA256, PROMPT_VERSION,
                                    interpreter_from_environment)


def reserve_call(ledger_path: Path, *, budget_start: int = 32, budget_limit: int = 60) -> None:
    """Reserve before each request, under a process-wide lock, preserving history."""
    lock_path=ledger_path.with_suffix(ledger_path.suffix+".lock")
    lock_path.parent.mkdir(parents=True,exist_ok=True)
    with lock_path.open("a+b") as lock:
        if os.name=="nt":
            import msvcrt
            lock.seek(0)
            if not lock.read(1):lock.seek(0);lock.write(b"0");lock.flush()
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_LOCK,1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(),fcntl.LOCK_EX)
        try:
            data=json.loads(ledger_path.read_text(encoding="utf-8"))
            count=data.get("reserved_calls")
            if (not isinstance(count,int) or isinstance(count,bool)
                    or not budget_start<=count<budget_limit):
                raise RuntimeError("Invocation ledger is outside its explicitly authorized budget.")
            data["reserved_calls"]=count+1
            temporary=ledger_path.with_suffix(".tmp")
            with temporary.open("w",encoding="utf-8",newline="\n") as handle:
                json.dump(data,handle,indent=2);handle.write("\n");handle.flush();os.fsync(handle.fileno())
            os.replace(temporary,ledger_path)
        finally:
            if os.name=="nt":
                lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(lock.fileno(),fcntl.LOCK_UN)


def main(source: str, destination: str, ledger: str,
         budget_start: int = 32, budget_limit: int = 60, invocation_reserved: bool = False,
         prompt_name: str = "original", revision: str = "dc595c0339ee58651182929837f0ebd25a4e956a",
         expected_snapshot: str | None = None) -> int:
    cases=json.loads(Path(source).read_text(encoding="utf-8"))
    interpreter=interpreter_from_environment(max_retries=0,max_attempts=1)
    destination_path = Path(destination)
    for case in cases:
        if not invocation_reserved:
            reserve_call(Path(ledger),budget_start=budget_start,budget_limit=budget_limit)
        captured_at=datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
        try:
            parsed,telemetry=interpreter.interpret_with_telemetry(case["notice"])
            extraction=parsed.model_dump(mode="json")
            parse_status="SUCCEEDED"
        except Exception as exc:
            telemetry=getattr(exc,"telemetry",{"status":"FAILED","provider_error":type(exc).__name__,"attempts":[]})
            extraction=None
            last=(telemetry.get("attempts") or [{}])[-1]
            parse_status=("PROVIDER_FAILED" if last.get("provider_error") or telemetry.get("provider_error")
                          else "STRUCTURED_PARSE_FAILED")
        usage=telemetry.get("usage_metadata") or {}
        row={"case_id":case["case_id"],"notice":case["notice"],"preferences":case.get("preferences",{}),
            "historical":case.get("historical",False),"prompt_name":prompt_name,"prompt_version":PROMPT_VERSION,
            "prompt_sha256":telemetry.get("prompt_sha256") or PROMPT_SHA256,"schema_version":INTERPRETATION_SCHEMA_VERSION,
            "model":telemetry.get("actual_model") or telemetry.get("requested_model"),
            "actual_model":telemetry.get("actual_model"),"requested_model":telemetry.get("requested_model"),
            "implementation_revision":revision,
            "captured_at_utc":captured_at,
            "provider_status":"FAILED" if telemetry.get("provider_error") else "SUCCEEDED",
            "parse_status":parse_status,"raw_model_output":telemetry.get("raw_response"),
            "raw_extraction":extraction,"model_usage":usage,
            "generation_settings":{"temperature":interpreter.config.temperature,
                "timeout_seconds":interpreter.config.timeout_seconds,
                "max_output_tokens":interpreter.config.max_output_tokens,
                "reasoning_effort":(interpreter.config.reasoning_effort or
                    ("none" if interpreter.config.model.casefold().startswith("gpt-5.4") else None)),
                "provider_retries":interpreter.config.max_retries,
                "interpretation_attempts":interpreter.config.max_attempts,
                "external_tracing":interpreter.config.tracing},
            "latency_seconds":telemetry.get("duration_seconds"),"telemetry":telemetry}
        destination_path.parent.mkdir(parents=True,exist_ok=True)
        with destination_path.open("a",encoding="utf-8",newline="\n") as handle:
            handle.write(json.dumps(row,ensure_ascii=False)+"\n");handle.flush();os.fsync(handle.fileno())
        if expected_snapshot:
            if row["actual_model"] and row["actual_model"] != expected_snapshot:
                print("Provider returned a different model snapshot.", file=sys.stderr)
                return 3
            if row["provider_status"] == "FAILED":
                tail = destination_path.read_text(encoding="utf-8").splitlines()[-2:]
                if len(tail) == 2 and all(json.loads(line)["provider_status"] == "FAILED" for line in tail):
                    print("Two consecutive provider failures. Capture stopped.", file=sys.stderr)
                    return 4
    return 0


if __name__=="__main__":
    start=int(sys.argv[4]) if len(sys.argv)>4 else 32
    limit=int(sys.argv[5]) if len(sys.argv)>5 else 60
    reserved=(len(sys.argv)>6 and sys.argv[6].casefold()=="true")
    raise SystemExit(main(sys.argv[1],sys.argv[2],sys.argv[3],start,limit,reserved,*sys.argv[7:10]))
