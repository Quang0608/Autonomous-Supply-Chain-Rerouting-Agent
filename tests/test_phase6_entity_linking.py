"""F3 resolver safety and operational repository tests."""
import hashlib
import json
from pathlib import Path

import pytest

from src.maritime.agent.entity_linking import EntityLinker
from src.maritime.agent.interpretation import CanonicalEntities, prepare_events
from src.maritime.agent.models import NoticeInterpretation
from src.maritime.port_metadata import METADATA
from src.maritime.repository import JsonMaritimeRepository

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/builds/research_1500"


@pytest.fixture(scope="module")
def repository():
    return JsonMaritimeRepository(DATA)


def test_reference_metadata_covers_frozen_ports_without_changing_operational_values(repository):
    canonical = repository.get_ports()
    metadata = repository.get_port_entity_metadata()
    document = json.loads(METADATA.read_text(encoding="utf8"))
    assert document["ports_sha256"] == hashlib.sha256((DATA / "ports.json").read_bytes()).hexdigest()
    assert len(metadata) == len(canonical)
    assert {row["port_id"] for row in metadata} == {row["port_id"] for row in canonical}
    assert not any("aliases" in row for row in canonical)
    assert all(row["region"] and row["provenance"] for row in metadata)


def test_alias_and_geo_conflict_are_preserved_in_normalization_evidence(repository):
    entities = CanonicalEntities(repository)
    raw = {"type": "PORT_CLOSURE", "target_port_text": "Port of Singapore",
           "start_time": "2027-01-01T00:00:00Z", "end_time": "2027-01-02T00:00:00Z",
           "affected_operations": ["ARRIVAL"]}
    for hint, expected in [(None, "RESOLVED"), ("NL", "AMBIGUOUS")]:
        evidence = []
        result, unresolved = prepare_events(
            NoticeInterpretation(events=[{**raw, "target_country_hint": hint}]),
            "f3", "ignored", entities=entities, entity_link_sink=evidence,
        )
        assert evidence[0]["mention"] == "Port of Singapore"
        assert evidence[0]["outcome"] == expected
        assert evidence[0]["candidates"][0]["port_id"] == "SGSIN"
        if hint:
            assert "target_port_id" not in result[0]
            assert unresolved[0].code == "CONFLICTING_ENTITY"
        else:
            assert not unresolved
            assert result[0]["target_port_id"] == "SGSIN"


def test_safety_for_exact_terminal_label_and_conflicting_id(repository):
    linker = CanonicalEntities(repository).linker
    assert linker.port("Singapore", entity_id="SGSIN", location_type="TERMINAL").outcome == "NOT_FOUND"
    assert linker.port(entity_id="SGSIN", region="Europe").canonical_id is None
    melbourne = linker.port("Port Melbourne")
    assert {c["port_id"] for c in melbourne.candidates} == {"AUMEL", "AUPOR"}
    assert melbourne.canonical_id is None
    assert linker.port("Antwerp").canonical_id == "BEANR"


@pytest.mark.parametrize("mention", [
    "Port of Singapore (SGSIN)", "Singapore (SGSIN)",
    "SGSIN (Singapore)", "Singapore (sgsin)",
])
def test_compound_port_name_and_id_resolve_only_when_consistent(repository, mention):
    result = CanonicalEntities(repository).linker.port(mention)
    assert result.outcome == "RESOLVED"
    assert result.canonical_id == "SGSIN"


def test_compound_port_conflicts_and_unknown_ids_are_preserved(repository):
    linker = CanonicalEntities(repository).linker
    conflict = linker.port("Singapore (NLRTM)")
    assert conflict.outcome == "AMBIGUOUS"
    assert conflict.reason == "ID_MENTION_CONFLICT"
    assert {row["port_id"] for row in conflict.candidates} == {"SGSIN", "NLRTM"}
    unknown = linker.port("Singapore (NOT-A-PORT)")
    assert unknown.outcome == "NOT_FOUND"
    assert unknown.reason == "UNKNOWN_ID"
    assert linker.port("Singapore (SGSIN)", country="Netherlands").reason == "GEOGRAPHIC_CONFLICT"


def test_compound_id_disambiguates_verified_name_and_unverified_name_stays_ambiguous(repository):
    linker = CanonicalEntities(repository).linker
    assert linker.port("Port Melbourne (AUPOR)").canonical_id == "AUPOR"
    unknown = linker.port("Some unverified name (SGSIN)")
    assert unknown.outcome == "AMBIGUOUS"
    assert unknown.reason == "COMPOUND_NAME_UNVERIFIED"
    assert linker.port("Port of Singapore (SGSIN)", location_type="TERMINAL").reason == "TERMINAL_UNSUPPORTED"


def test_fuzzy_port_candidate_still_requires_user_confirmation(repository):
    result = CanonicalEntities(repository).linker.port("Singapure")
    assert result.outcome == "AMBIGUOUS"
    assert result.reason == "FUZZY_CONFIRMATION"
    assert "SGSIN" in {row["port_id"] for row in result.candidates}
    assert result.canonical_id is None


def test_json_metadata_compound_resolution_is_canonical(repository):
    result = CanonicalEntities(repository).linker.port("Port of Singapore (SGSIN)")
    assert (result.outcome, result.canonical_id) == ("RESOLVED", "SGSIN")


def test_uncertain_and_competing_service_endpoints_never_bind():
    ports = [{"port_id": "P1", "name": "Harbour"}, {"port_id": "P2", "name": "Haven"}]
    services = [{"service_id": key, "origin_port_id": "P1", "destination_port_id": "P2"}
                for key in ("S1", "S2")]
    linker = EntityLinker(ports, services)
    result = linker.service("Service from Harbour to Haven")
    assert result.outcome == "AMBIGUOUS"
    assert {row["service_id"] for row in result.candidates} == {"S1", "S2"}
    assert linker.service("  s2  ").canonical_id == "S2"
    assert linker.service("Harbr to Haven").canonical_id is None
    assert linker.service("s2", country="NL").canonical_id is None


def test_evaluation_inputs_and_labels_reference_real_operational_ids(repository):
    folder = ROOT / "evaluation/entity_linking"
    raw = (folder / "cases.jsonl").read_bytes()
    freeze = json.loads((folder / "freeze.json").read_text(encoding="utf8"))
    assert hashlib.sha256(raw).hexdigest() == freeze["dataset_sha256"]
    cases = [json.loads(line) for line in raw.splitlines()]
    ports = {row["port_id"] for row in repository.get_ports()}
    services = {row["service_id"] for row in repository.get_services()}
    assert len(cases) == len({row["case_id"] for row in cases}) == 108
    for case in cases:
        assert set(case["expected_ids"]) <= (ports if case["kind"] == "port" else services)
        assert case["explanation"]
        if case["outcome"] == "RESOLVED":
            assert len(case["expected_ids"]) == 1
    splits = [{r["group"] for r in cases if r["split"] == name} for name in ("development", "held_out")]
    assert not splits[0] & splits[1]
