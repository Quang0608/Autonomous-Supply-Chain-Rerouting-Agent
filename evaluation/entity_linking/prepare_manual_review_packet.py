"""Create a human-review copy of the frozen F3 entity labels without changing them."""
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "evaluation/entity_linking/cases.jsonl"
OUTPUT = ROOT / "evaluation/entity_linking/review_packet.csv"
MANIFEST = ROOT / "evaluation/entity_linking/review_packet_manifest.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    cases = [json.loads(line) for line in SOURCE.read_text(encoding="utf-8").splitlines() if line.strip()]
    fields = [
        "case_id", "split", "group", "kind", "mention", "country_hint", "region_hint",
        "location_type", "current_outcome", "current_expected_ids", "current_explanation",
        "reviewer_outcome", "reviewer_expected_ids", "reviewer_rationale",
        "reviewer_name", "review_date_utc", "independent_review_complete",
    ]
    with OUTPUT.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for case in cases:
            source = case.get("input", {})
            writer.writerow({
                "case_id": case["case_id"], "split": case["split"], "group": case.get("group", ""),
                "kind": case.get("kind", ""), "mention": source.get("mention", ""),
                "country_hint": source.get("country_hint", ""), "region_hint": source.get("region_hint", ""),
                "location_type": source.get("location_type", ""),
                "current_outcome": case["outcome"],
                "current_expected_ids": ";".join(case.get("expected_ids", [])),
                "current_explanation": case.get("explanation", ""),
                "reviewer_outcome": "", "reviewer_expected_ids": "", "reviewer_rationale": "",
                "reviewer_name": "", "review_date_utc": "", "independent_review_complete": "",
            })
    manifest = {
        "packet_version": "phase6-2F3-independent-label-review-v1",
        "source": str(SOURCE.relative_to(ROOT)).replace("\\", "/"),
        "source_sha256": sha256(SOURCE),
        "packet": str(OUTPUT.relative_to(ROOT)).replace("\\", "/"),
        "packet_sha256": sha256(OUTPUT),
        "case_count": len(cases),
        "review_status": "PENDING_INDEPENDENT_REVIEW",
        "reviewer_approval_recorded": False,
        "instructions": "Review each frozen expected outcome and canonical ID independently against the source and operational semantics. Do not treat current labels or model predictions as review evidence. Record reviewer identity, date, decision, and rationale.",
    }
    MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
