"""Read-only adapters for the existing maritime engines."""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .. import phase3, phase4
from ..recovery_preferences import RecoveryPreferences
from .evidence import sha256
from .interpretation import EntitySource
from .models import Claim, DatasetIdentity, ImpactRecord, Record, RecoveryRecord, ValidatedScenario


class OperationalRepository(EntitySource, Protocol):
    backend: str
    data_dir: Path
    dataset_manifest_sha256: str
    canonical_file_sha256: dict[str, str]
    last_investigation: dict

    def get_investigation_service_context(self, service_id: str) -> dict: ...

    def get_investigation_port_context(self, port_id: str) -> dict: ...

    def close(self) -> None: ...


class ToolIntegrityError(RuntimeError):
    """The engines or operational snapshots disagree."""


class EmbeddedImpactMismatch(ToolIntegrityError):
    """Phase 4's embedded Phase 3 result disagrees with the explicit result."""


_FILES = ("ports.json", "services.json", "shipments.json", "route_plans.json")
_FINISHED_FIXED_PLAN = {"DELAYED", "DEADLINE_MISSED"}
_SEARCH_SCOPE = (
    "max_hops", "horizon_days", "departures_per_service",
    "max_expansions", "max_candidates", "max_labels_per_port",
)


def read_dataset_identity(dataset_dir: Path) -> DatasetIdentity:
    root = dataset_dir.resolve()
    paths = {name: (root / name).resolve() for name in (*_FILES, "dataset_manifest.json")}
    if any(not path.is_relative_to(root) for path in paths.values()):
        raise ToolIntegrityError("A canonical data file resolves outside the configured dataset.")
    manifest = paths["dataset_manifest.json"].read_bytes()
    hashes = {name: sha256(paths[name].read_bytes()) for name in _FILES}
    declared = json.loads(manifest).get("canonical_file_sha256")
    if declared is not None and declared != hashes:
        raise ToolIntegrityError("Canonical data files disagree with the dataset manifest.")
    return DatasetIdentity(manifest_sha256=sha256(manifest), canonical_file_sha256=hashes)


def _indexed(rows: list[dict]) -> dict[str, tuple[int, dict]]:
    index = {row["shipment_id"]: (offset, row) for offset, row in enumerate(rows)}
    if len(index) != len(rows):
        raise ToolIntegrityError("An engine returned duplicate shipment IDs.")
    return index


def _scenario_hash(payload: Record) -> str:
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode())


def _impact_signature(raw: dict) -> str:
    # A digest keeps the full cohort outside the graph's serializable state.
    return _scenario_hash({
        "scenario": raw["scenario"],
        "impacts": sorted(raw["impacts"], key=lambda row: row["shipment_id"]),
        "no_recovery": sorted(raw["no_recovery"], key=lambda row: row["shipment_id"]),
        "report": raw["report"],
    })


@dataclass(frozen=True)
class ImpactResult:
    records: list[ImpactRecord]
    summary: Record
    signature: str
    claims: list[Claim]


@dataclass(frozen=True)
class RecoveryResult:
    records: list[RecoveryRecord]
    summary: Record
    claims: list[Claim]


class MaritimeTools:
    def __init__(self, dataset: Path, repository: OperationalRepository,
                 identity: DatasetIdentity, backend: str):
        self.dataset = dataset
        self.repository = repository
        self.identity = identity
        self.backend = backend

    def verify_identity(self) -> None:
        if (self.repository.data_dir.resolve() != self.dataset.resolve()
                or self.repository.backend != self.backend
                or self.repository.dataset_manifest_sha256 != self.identity.manifest_sha256
                or self.repository.canonical_file_sha256 != self.identity.canonical_file_sha256
                or read_dataset_identity(self.dataset) != self.identity):
            raise ToolIntegrityError("The configured dataset or repository identity changed.")

    def analyze(self, scenario: ValidatedScenario) -> dict:
        self.verify_identity()
        event, impacts, outcomes, report = phase3.analyze(
            self.dataset, scenario.phase3_payload(), repository=self.repository, investigation="full",
        )
        return {"scenario": event, "impacts": impacts, "no_recovery": outcomes, "report": report}

    def summarize_impact(self, scenario: ValidatedScenario, raw: dict, evidence_id: str) -> ImpactResult:
        self.verify_identity()
        manifest = raw["report"]["manifest"]
        payload = scenario.phase3_payload()
        if (raw["scenario"] != payload or manifest["scenario_id"] != scenario.scenario_id
                or manifest["scenario_sha256"] != _scenario_hash(payload)
                or manifest["dataset_manifest_sha256"] != self.identity.manifest_sha256):
            raise ToolIntegrityError("Phase 3 reported a different scenario or dataset.")
        impact = _indexed(raw["impacts"])
        outcomes = _indexed(raw["no_recovery"])
        summary = raw["report"]["summary"]
        if (len(outcomes) != manifest["counts"]["shipments"]
                or len(outcomes) != summary["total_shipments"]
                or len(impact) != summary["affected_shipments"]
                or set(impact) != {sid for sid, (_, row) in outcomes.items() if row["status"] != "UNAFFECTED"}
                or any(row["plan_id"] != outcomes[sid][1]["plan_id"]
                       or not row["causes"] or not (row["directly_affected"] or row["indirectly_affected"])
                       for sid, (_, row) in impact.items())):
            raise ToolIntegrityError("Phase 3 affected membership or cohort is inconsistent.")
        records = []
        claims = [Claim(evidence_id=evidence_id, evidence_pointer="/report/summary",
                        facts={"affected_shipments": len(impact)})]
        for sid, (offset, row) in sorted(impact.items()):
            outcome_offset, outcome = outcomes[sid]
            fixed_eta = outcome["baseline_eta"] if outcome["status"] in _FINISHED_FIXED_PLAN else None
            records.append(ImpactRecord(**row, fixed_plan_status=outcome["status"],
                                        fixed_plan_destination_eta=fixed_eta, evidence_id=evidence_id))
            claims.append(Claim(evidence_id=evidence_id, evidence_pointer=f"/impacts/{offset}",
                                facts={"shipment_id": sid, "plan_id": row["plan_id"], "causes": row["causes"]}))
            if fixed_eta is not None:
                claims.append(Claim(evidence_id=evidence_id, evidence_pointer=f"/no_recovery/{outcome_offset}",
                                    facts={"shipment_id": sid, "baseline_eta": fixed_eta,
                                           "deadline": outcome["deadline"]}))
        return ImpactResult(records, summary, _impact_signature(raw), claims)

    def recover(self, scenario: ValidatedScenario, policy: dict, preferences: RecoveryPreferences) -> dict:
        self.verify_identity()
        return phase4.recover_ranked(
            self.dataset, scenario.phase3_payload(), policy, preferences=preferences, repository=self.repository,
        )

    def summarize_recovery(
        self, scenario: ValidatedScenario, impact_signature: str, impacts: list[ImpactRecord],
        raw: dict, policy: dict, preferences: RecoveryPreferences, evidence_id: str,
    ) -> RecoveryResult:
        self.verify_identity()
        embedded = {"scenario": raw["scenario"], "impacts": raw["phase3_impacts"],
                    "no_recovery": raw["no_recovery"], "report": raw["phase3_report"]}
        if _impact_signature(embedded) != impact_signature:
            raise EmbeddedImpactMismatch("Phase 4 embedded Phase 3 evidence disagrees with explicit Phase 3.")
        ranked = raw["ranked_recovery"]
        by_rank = _indexed(ranked["results"])
        legacy = _indexed(raw["recovery_results"])
        if (ranked["scenario_id"] != scenario.scenario_id
                or ranked["objective"] != preferences.objective.value or ranked["requested_top_k"] != preferences.top_k
                or set(by_rank) != set(legacy) or set(legacy) != set(_indexed(raw["no_recovery"]))):
            raise ToolIntegrityError("Phase 4 ranked recovery cohort, scenario or preferences are inconsistent.")
        validation_counts = Counter(record["shipment_id"] for record in raw["constraint_validation"])
        records = []
        claims = []
        for impact in impacts:
            sid = impact.shipment_id
            offset, row = by_rank[sid]
            legacy_row = legacy[sid][1]
            status = row["recovery_status"]
            completeness = row["search_completeness_status"]
            diagnostics = row["search_diagnostics"]
            alternatives = row["ranked_alternatives"]
            if (row["scenario_id"] != scenario.scenario_id or legacy_row["plan_id"] != impact.plan_id
                    or row["legacy_recovery_status"] != legacy_row["recovery_status"] or status == "UNCHANGED"
                    or row["ranking_objective"] != ranked["objective"]
                    or row["effective_request_constraints"] != preferences.as_dict()
                    or row["actual_alternatives_returned"] != len(alternatives)
                    or len(alternatives) > preferences.top_k
                    or [alternative["rank"] for alternative in alternatives] != list(range(1, len(alternatives) + 1))
                    or len({alternative["alternative_id"] for alternative in alternatives}) != len(alternatives)
                    or any(not alternative["constraint_validation"] or any(
                        check["result"] != "PASS" for check in alternative["constraint_validation"]
                    ) for alternative in alternatives)
                    or (status == "RECOVERED" and (not alternatives
                                                   or completeness != "EXHAUSTIVE_WITHIN_DECLARED_SCOPE"))):
                raise ToolIntegrityError("Phase 4 returned inconsistent or unvalidated recovery evidence.")
            selected = alternatives[0] if status == "RECOVERED" else None
            records.append(RecoveryRecord(
                shipment_id=sid, plan_id=impact.plan_id, decision=_decision(status, completeness, impact),
                recovery_status=status, legacy_recovery_status=row["legacy_recovery_status"],
                reason_code=row["reason_code"], reason=row["reason"], legacy_reason=legacy_row.get("reason"),
                ranking_objective=row["ranking_objective"],
                effective_request_constraints=row["effective_request_constraints"],
                effective_latest_arrival=row["effective_latest_arrival"], deadline=impact.deadline,
                fixed_plan_destination_eta=impact.fixed_plan_destination_eta,
                search_completeness_status=completeness,
                search_scope={key: policy[key] for key in _SEARCH_SCOPE if key in policy}
                if diagnostics.get("search_performed") else None,
                search_diagnostics=diagnostics, ranked_alternatives=alternatives,
                selected_recommendation=selected,
                missing_information=sorted(set(
                    legacy_row.get("missing_information", []) + diagnostics.get("missing_information", [])
                )), runtime_validation={
                    "legacy_record_count": validation_counts[sid],
                    "legacy_records_pointer": "/constraint_validation",
                    "rank_checks": diagnostics.get("rank_validation"),
                }, evidence_id=evidence_id,
            ))
            pointer = f"/ranked_recovery/results/{offset}"
            claims.append(Claim(evidence_id=evidence_id, evidence_pointer=pointer,
                                facts={"shipment_id": sid, "recovery_status": status,
                                       "search_completeness_status": completeness}))
            if selected:
                keys = ("alternative_id", "final_eta", "hard_deadline", "full_revised_modeled_cost_usd",
                        "additional_cost_vs_original_usd")
                claims.append(Claim(evidence_id=evidence_id, evidence_pointer=f"{pointer}/ranked_alternatives/0",
                                    facts={key: selected[key] for key in keys}))
        return RecoveryResult(records, {
            "status_counts": dict(Counter(row.recovery_status for row in records)),
            "search_completeness_counts": dict(Counter(row.search_completeness_status for row in records)),
        }, claims)


def _decision(status: str, completeness: str, impact: ImpactRecord) -> str:
    if status in {"NO_FEASIBLE_ROUTE", "DEADLINE_INFEASIBLE"}:
        if completeness == "EXHAUSTIVE_WITHIN_DECLARED_SCOPE":
            return "REPORT_SCOPED_NON_RECOVERY"
        if completeness in {"SEARCH_LIMIT_REACHED", "RECURRENCE_LOOKAHEAD_LIMIT_REACHED"}:
            return "REPORT_SEARCH_INCONCLUSIVE"
        if (status == "DEADLINE_INFEASIBLE" and completeness == "NOT_SEARCHED"
                and impact.fixed_plan_status == "DEADLINE_MISSED" and impact.fixed_plan_destination_eta
                and phase3.parse_time(impact.fixed_plan_destination_eta) > phase3.parse_time(impact.deadline)):
            return "REPORT_FIXED_PLAN_DEADLINE_MISS"
    return {
        "RECOVERED": "RECOMMEND_FEASIBLE_RECOVERY",
        "NO_REROUTE_REQUIRED": "RETAIN_FIXED_PLAN",
        "OPERATOR_INTERVENTION_REQUIRED": "ESCALATE_TO_OPERATOR",
        "SEARCH_LIMIT_REACHED": "REPORT_SEARCH_INCONCLUSIVE",
    }.get(status, "UNSCORABLE")
