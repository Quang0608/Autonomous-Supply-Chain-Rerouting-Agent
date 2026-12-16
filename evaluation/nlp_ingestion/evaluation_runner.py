"""Score saved model observations without invoking a provider or exposing answers."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from metrics import score

ROOT = Path(__file__).resolve().parent

def load_cases(split: str) -> list[dict]:
    path = ROOT / split / "cases.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("development","held_out"), required=True)
    parser.add_argument("--replay", type=Path, required=True,
        help="JSONL: case_id, raw_extraction, execution_decision, provider/parse status, usage, latency")
    parser.add_argument("--output", type=Path, required=True)
    args=parser.parse_args()
    cases=load_cases(args.split)
    observations=[json.loads(line) for line in args.replay.read_text(encoding="utf-8").splitlines() if line.strip()]
    predictions={item["case_id"]:item for item in observations}
    if len(predictions)!=len(observations): raise ValueError("Replay contains duplicate case IDs.")
    unknown=set(predictions)-{case["case_id"] for case in cases}
    if unknown: raise ValueError(f"Replay contains cases outside the selected split: {sorted(unknown)}")
    result={"suite":"phase6-natural-language-ingestion-v1","split":args.split,
        "evaluated_at_utc":datetime.now(timezone.utc).isoformat(),
        "method":"saved-output replay; no provider calls","metrics":score(cases,predictions)}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="metrics"},indent=2))
    return 0

if __name__=="__main__": raise SystemExit(main())
