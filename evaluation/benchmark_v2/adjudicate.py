"""Explicit human review workflow for benchmark v2 candidate references."""
import argparse, json
from pathlib import Path

ROOT=Path(__file__).resolve().parent

def main():
 p=argparse.ArgumentParser(description=__doc__); p.add_argument("scenario",choices=[f"SC-{i:03}" for i in range(1,16)]); p.add_argument("decision",choices=("APPROVED","NEEDS_CORRECTION","INCONCLUSIVE")); p.add_argument("--reviewer",required=True); p.add_argument("--justification",required=True); a=p.parse_args()
 if not a.justification.strip(): p.error("--justification must not be empty")
 path=ROOT/"scenarios"/a.scenario/"metadata.json"; data=json.loads(path.read_text(encoding="utf-8"))
 data["verification_status"]=a.decision; data["reviewer_decision"]={"status":a.decision,"reviewer":a.reviewer,"justification":a.justification.strip()}
 path.write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
 report=ROOT/"scenarios"/a.scenario/"review.md"; text=report.read_text(encoding="utf-8")
 import re
 text=re.sub(r"- Decision: .*\n- Reviewer: .*\n- Justification: .*",f"- Decision: {a.decision}\n- Reviewer: {a.reviewer}\n- Justification: {a.justification.strip()}",text)
 report.write_text(text,encoding="utf-8")
 print(f"Recorded explicit review for {a.scenario}: {a.decision}")

if __name__=="__main__": main()
