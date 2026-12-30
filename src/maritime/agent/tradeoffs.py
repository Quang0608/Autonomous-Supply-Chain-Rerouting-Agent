"""Bound a single hypothetical change using Phase 4 rejection evidence."""
from datetime import timedelta
from decimal import Decimal

from ..phase3 import iso, parse_time


FAILURE_BY_FIELD = {
    "max_additional_cost_usd": "MAX_ADDITIONAL_MODELED_COST",
    "latest_arrival": "REQUEST_LATEST_ARRIVAL",
}


def proposed_bound(field, original, recovery):
    """Choose the first evidenced bound within $500 per shipment or 48 hours."""
    candidates = []
    for row in recovery:
        if row.search_completeness_status != "EXHAUSTIVE_WITHIN_DECLARED_SCOPE":
            continue
        if row.reason_code != "REQUEST_CONSTRAINTS_EXCLUDE_ALL_BASE_FEASIBLE_ROUTES":
            continue
        for rejected in row.search_diagnostics.get("rejected_candidates", []):
            if (rejected.get("stage") == "REQUEST_PREFERENCES"
                    and rejected.get("failure_reasons") == [FAILURE_BY_FIELD[field]]):
                candidates.append((row, rejected))
    if field == "max_additional_cost_usd":
        current = Decimal(str(original))
        values = [Decimal(str(item["modeled_additional_cost_usd"])) for _, item in candidates
                  if item.get("modeled_additional_cost_usd") is not None]
        return min((str(value) for value in values if current < value <= current + 500),
                   key=Decimal, default=None)
    current = parse_time(original)
    values = [parse_time(item["modeled_final_eta"]) for _, item in candidates
              if item.get("modeled_final_eta")]
    first = min((value for value in values if current < value <= current + timedelta(hours=48)),
                default=None)
    return iso(first) if first is not None else None


def option_question(options):
    lines = []
    for option in options:
        field, value = option["field"], option["value"]
        change = (f"additional-cost limit of ${value} per shipment" if field == "max_additional_cost_usd"
                  else f"latest arrival of {value}")
        examples = ", ".join(
            f"{row['shipment_id']} arrives {row['eta']} at ${row['additional_cost_usd']} additional modeled cost"
            for row in option["modeled_gains"][:3])
        lines.append(f"{option['option_id']}: {change}, {len(option['modeled_gains'])} additional "
                     f"recovery result(s). {examples}.")
    return ("Hypothetical modeled options. " + " ".join(lines)
            + " Reply with an option ID, propose a revised value, or decline to keep the current requirements.")
