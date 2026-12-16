"""Runs in the baseline source archive to preserve its prompt and schema."""
from __future__ import annotations
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from src.maritime.agent.llm import (INTERPRETATION_SCHEMA_VERSION, PROMPT_VERSION,
                                    interpreter_from_environment)


def main(source: str, destination: str) -> int:
    cases=json.loads(Path(source).read_text(encoding="utf-8"))
    interpreter=interpreter_from_environment(max_retries=0,max_attempts=1)
    rows=[]
    for case in cases:
        captured_at=datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
        try:
            parsed,telemetry=interpreter.interpret_with_telemetry(case["notice"])
            extraction=parsed.model_dump(mode="json")
            parse_status="SUCCEEDED"
        except Exception as exc:
            telemetry=getattr(exc,"telemetry",{"status":"FAILED","provider_error":type(exc).__name__,"attempts":[]})
            extraction=None
            parse_status="FAILED"
        usage=telemetry.get("usage_metadata") or {}
        rows.append({"case_id":case["case_id"],"notice":case["notice"],"preferences":case.get("preferences",{}),
            "historical":case.get("historical",False),"prompt_name":"original","prompt_version":PROMPT_VERSION,
            "prompt_sha256":telemetry.get("prompt_sha256"),"schema_version":INTERPRETATION_SCHEMA_VERSION,
            "model":telemetry.get("actual_model") or telemetry.get("requested_model"),
            "implementation_revision":"dc595c0339ee58651182929837f0ebd25a4e956a",
            "captured_at_utc":captured_at,"provider_status":telemetry.get("status","FAILED"),
            "parse_status":parse_status,"raw_model_output":telemetry.get("raw_response"),
            "raw_extraction":extraction,"model_usage":usage,
            "latency_seconds":telemetry.get("duration_seconds"),"telemetry":telemetry})
    Path(destination).write_text("".join(json.dumps(row,ensure_ascii=False)+"\n" for row in rows),encoding="utf-8")
    return 0


if __name__=="__main__":
    raise SystemExit(main(sys.argv[1],sys.argv[2]))
