"""Validated request-scoped preferences for ranked recovery."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any, Mapping

from .phase3 import iso, parse_time

PREFERENCES_SCHEMA = "1.0"
MAX_TOP_K = 20
_FIELDS = {"schema_version", "objective", "top_k", "max_additional_cost_usd",
           "max_transfers", "latest_arrival", "diversity_mode"}


class RankingObjective(str, Enum):
    MIN_COST = "MIN_COST"
    EARLIEST_ETA = "EARLIEST_ETA"
    MIN_LEGS = "MIN_LEGS"


class DiversityMode(str, Enum):
    NONE = "NONE"
    ROUTE = "ROUTE"


@dataclass(frozen=True)
class RecoveryPreferences:
    objective: RankingObjective = RankingObjective.MIN_COST
    top_k: int = 5
    max_additional_cost_usd: Decimal | None = None
    max_transfers: int | None = None
    latest_arrival: str | None = None
    diversity_mode: DiversityMode = DiversityMode.NONE

    def __post_init__(self):
        objective = self.objective
        diversity = self.diversity_mode
        if isinstance(objective, str):
            try:
                object.__setattr__(self, "objective", RankingObjective(objective))
            except ValueError as exc:
                raise ValueError(f"unknown ranking objective: {objective!r}") from exc
        elif not isinstance(objective, RankingObjective):
            raise ValueError("objective must be a RankingObjective")
        if isinstance(diversity, str):
            try:
                object.__setattr__(self, "diversity_mode", DiversityMode(diversity))
            except ValueError as exc:
                raise ValueError(f"unknown diversity mode: {diversity!r}") from exc
        elif not isinstance(diversity, DiversityMode):
            raise ValueError("diversity_mode must be a DiversityMode")
        if isinstance(self.top_k, bool) or not isinstance(self.top_k, int):
            raise ValueError("top_k must be an integer")
        if not 1 <= self.top_k <= MAX_TOP_K:
            raise ValueError(f"top_k must be between 1 and {MAX_TOP_K}")
        if self.max_transfers is not None and (
            isinstance(self.max_transfers, bool) or not isinstance(self.max_transfers, int)
            or self.max_transfers < 0
        ):
            raise ValueError("max_transfers must be a nonnegative integer")
        if self.max_additional_cost_usd is not None:
            try:
                amount = Decimal(str(self.max_additional_cost_usd))
            except (InvalidOperation, ValueError) as exc:
                raise ValueError("max_additional_cost_usd must be finite and nonnegative") from exc
            if not amount.is_finite() or amount < 0:
                raise ValueError("max_additional_cost_usd must be finite and nonnegative")
            object.__setattr__(self, "max_additional_cost_usd", amount)
        if self.latest_arrival is not None:
            if not isinstance(self.latest_arrival, str):
                raise ValueError("latest_arrival must be a timezone-aware ISO-8601 string")
            try:
                object.__setattr__(self, "latest_arrival", iso(parse_time(self.latest_arrival)))
            except (TypeError, ValueError) as exc:
                raise ValueError("latest_arrival must be a timezone-aware ISO-8601 string") from exc

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any] | None = None) -> "RecoveryPreferences":
        if values is None:
            return cls()
        if not isinstance(values, Mapping):
            raise ValueError("preferences must be an object")
        unknown = set(values) - _FIELDS
        if unknown:
            raise ValueError(f"unknown recovery preference field(s): {', '.join(sorted(unknown))}")
        schema = values.get("schema_version", PREFERENCES_SCHEMA)
        if schema != PREFERENCES_SCHEMA:
            raise ValueError(f"unsupported recovery preferences schema_version: {schema!r}")
        return cls(
            objective=values.get("objective", RankingObjective.MIN_COST),
            top_k=values.get("top_k", 5),
            max_additional_cost_usd=values.get("max_additional_cost_usd"),
            max_transfers=values.get("max_transfers"),
            latest_arrival=values.get("latest_arrival"),
            diversity_mode=values.get("diversity_mode", DiversityMode.NONE),
        )

    def as_dict(self) -> dict:
        return {
            "schema_version": PREFERENCES_SCHEMA,
            "objective": self.objective.value,
            "top_k": self.top_k,
            "max_additional_cost_usd": (format(self.max_additional_cost_usd, "f")
                                         if self.max_additional_cost_usd is not None else None),
            "max_transfers": self.max_transfers,
            "latest_arrival": self.latest_arrival,
            "diversity_mode": self.diversity_mode.value,
        }
