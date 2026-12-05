"""Artifact identities and write guards shared by benchmark commands."""

import hashlib
import json
import tempfile
from pathlib import Path

BENCHMARK = Path(__file__).resolve().parent
ROOT = BENCHMARK.parents[1]
DATASET = ROOT / "data/builds/research_1500"
POLICY = ROOT / "config/recovery_policy.json"
DATASET_SHA = "b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46"
POLICY_SHA = "93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0"
SCENARIOS = tuple(f"SC-{index:03}" for index in range(1, 16))
HISTORICAL = ("SC-001", "SC-002", "SC-004", "SC-007", "SC-008", "SC-012")
DISPOSITIONS = {"PENDING_REVIEW", "APPROVED", "NEEDS_CORRECTION", "INCONCLUSIVE"}


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def identity(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def write_text(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = value.encode("utf-8")
    if path.exists() and path.read_bytes() == payload:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary.write(payload)
        tmp_path = Path(temporary.name)
    try:
        tmp_path.replace(path)
    finally:
        tmp_path.unlink(missing_ok=True)


def write_json(path, value):
    write_text(path, json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


def verify_hash(path, expected):
    if sha(path) != expected:
        raise ValueError(f"SHA-256 mismatch: {path}")


def verify_frozen_inputs():
    manifest = DATASET / "dataset_manifest.json"
    verify_hash(manifest, DATASET_SHA)
    verify_hash(POLICY, POLICY_SHA)
    for filename, expected in read(manifest)["canonical_file_sha256"].items():
        verify_hash(DATASET / filename, expected)
    historical = read(BENCHMARK / "reference_engine/historical_sha256.json")
    paths = {f"evaluation/{group}/{sid}.json" for sid in HISTORICAL
             for group in ("ground_truth", "comparisons")}
    paths.update(f"examples/phase5/{sid}/{name}" for sid in HISTORICAL
                 for name in ("notice.txt", "scenario.json"))
    if set(historical) != paths:
        raise ValueError("Incomplete historical ledger")
    baseline = read(BENCHMARK / "reports/artifact_inventory.json")["artifacts"]
    for filename, expected in historical.items():
        verify_hash(ROOT / filename, expected)
        if expected != baseline[filename]["sha256"]:
            raise ValueError(f"Historical ledger differs from the B1 inventory: {filename}")


def guard_mutation(root):
    if (root / "manifest.json").exists() or any((root / "releases").glob("*/manifest.json")):
        raise ValueError("Benchmark mutation blocked by a release manifest")


def input_hashes(folder):
    return {f"{key}_sha256": sha(folder / filename) for key, filename in
            (("notice", "notice.txt"), ("scenario_input", "scenario.json"),
             ("reference", "reference.json"))}
