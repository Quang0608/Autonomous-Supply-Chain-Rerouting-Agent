"""Independently replay a proposed timed suffix against the canonical model."""

from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from .artifacts import DATASET, POLICY
from .reference_engine.independent_reference import (
    EPOCH, _departures, _event_blocks, inside, instant, load_policy, load_world,
)
from .scoring_contract import route_legs, timestamp


class RouteValidator:
    def __init__(self):
        world = load_world(DATASET)
        self.shipments = {row["shipment_id"]: row for row in world["shipments"]}
        self.plans = {row["shipment_id"]: row for row in world["route_plans"]}
        self.services = {row["service_id"]: row for row in world["services"]}
        self.policy = load_policy(POLICY)

    def __call__(self, sid, recovery, impact, events, route):
        """Return feasibility and first-three scope membership as separate facts."""
        try:
            return self._validate(sid, recovery, impact, events, route)
        except (KeyError, TypeError, ValueError, ArithmeticError) as error:
            return {"valid": False, "reason": f"Malformed or unsupported itinerary: {error}"}

    def _validate(self, sid, recovery, impact, events, route):
        legs = route_legs(route)
        if not legs or len(legs) > self.policy["max_hops"] or "earliest_recovery_time" not in recovery:
            return {"valid": False, "reason": "Unsupported recovery state or replacement hop count"}
        shipment, plan = self.shipments[sid], self.plans[sid]
        prefix_count = len(recovery["completed_prefix_leg_ids"])
        prefix = plan["ordered_legs"][:prefix_count]
        actual = {row["leg_id"]: row["actual_arrival"] for row in impact["modeled_timeline"]}
        previous = timestamp(actual[recovery["completed_prefix_leg_ids"][-1]]) if prefix else None
        ready = timestamp(recovery["earliest_recovery_time"])
        horizon = ready + timedelta(days=self.policy["horizon_days"])
        current = recovery["recovery_port_id"]
        visited, in_scope = {current}, True
        teu = Decimal(shipment["cargo_teu"])
        cost = Decimal(0)
        for leg in legs:
            service = self.services[leg["service_id"]]
            destination = service["destination_port_id"]
            departure, arrival = timestamp(leg["departure_time"]), timestamp(leg["arrival_time"])
            anchor = Decimal(self.policy["departure_anchor_day"])
            period = Decimal(service["departure_frequency_days"]) * 86400
            elapsed = departure - EPOCH
            seconds = Decimal(elapsed.days * 86400 + elapsed.seconds) + Decimal(elapsed.microseconds) / 1000000
            eligible = (current == service["origin_port_id"] == leg["origin_port_id"]
                        and destination == leg["destination_port_id"] and destination not in visited
                        and ready <= departure <= horizon and arrival <= horizon
                        and (seconds - anchor * 86400) % period == 0
                        and shipment["cargo_class"] in service["cargo_classes"]
                        and teu <= Decimal(service["capacity_teu"])
                        and not _event_blocks(departure, current, service["service_id"], previous, events))
            if not eligible:
                return {"valid": False, "reason": "Continuity, recurrence, readiness, horizon, disruption, cargo or capacity violation"}
            in_scope = in_scope and departure in _departures(ready, service, self.policy)
            delay = sum(Decimal(str(event["delay_hours"])) for event in events
                        if event["type"] == "SERVICE_DELAY" and event["target_service_id"] == service["service_id"]
                        and inside(departure, timestamp(event["start_time"]), timestamp(event["end_time"])))
            modeled_arrival = departure + timedelta(seconds=float(Decimal(service["transit_days"]) * 86400 + delay * 3600))
            leg_cost = (Decimal(service["cost_per_teu_usd"]) * teu).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
            if arrival != modeled_arrival or Decimal(str(leg["modeled_cost_usd"])) != leg_cost:
                return {"valid": False, "reason": "Arrival or modeled leg cost differs from independent calculation"}
            if any(event["type"] == "PORT_CLOSURE" and event["target_port_id"] == destination
                   and "ARRIVAL" in event["affected_operations"]
                   and inside(arrival, timestamp(event["start_time"]), timestamp(event["end_time"])) for event in events):
                return {"valid": False, "reason": "Arrival closure"}
            cost += leg_cost
            visited.add(destination)
            current, previous = destination, arrival
            ready = arrival + timedelta(hours=float(service["min_transfer_hours"]))
        deadline = instant(shipment["delivery_deadline"])
        if current != shipment["destination_port_id"] or previous > deadline:
            return {"valid": False, "reason": "Destination or hard deadline violated"}
        total = cost + sum(Decimal(row["modeled_cost_usd"]) for row in prefix)
        additional = total - sum(Decimal(row["modeled_cost_usd"]) for row in plan["ordered_legs"])
        expected = {
            "eta": previous, "final_eta": previous, "hard_deadline": deadline,
            "total_cost_usd": total, "full_revised_modeled_cost_usd": total,
            "additional_cost_usd": additional, "additional_cost_vs_original_usd": additional,
            "modeled_replacement_cost_usd": cost,
        }
        for key, value in expected.items():
            if key in route:
                supplied = timestamp(route[key]) if isinstance(value, type(previous)) else Decimal(str(route[key]))
                if supplied != value:
                    return {"valid": False, "reason": f"Incorrect {key}"}
        full = route.get("full_revised_itinerary")
        if full is not None and (full[prefix_count:] != legs or not self._prefix_matches(full[:prefix_count], prefix, actual, recovery)):
            return {"valid": False, "reason": "Completed prefix or revised itinerary differs from canonical evidence"}
        return {"valid": True, "within_first_three_scope": in_scope, "eta": previous.isoformat(),
                "total_cost_usd": str(total), "additional_cost_usd": str(additional),
                "hard_deadline": deadline.isoformat()}

    @staticmethod
    def _prefix_matches(supplied, expected, actual, recovery):
        if len(supplied) != len(expected):
            return False
        for leg, canonical, leg_id in zip(supplied, expected, recovery["completed_prefix_leg_ids"], strict=True):
            if leg.get("leg_id") != leg_id or any(leg.get(key) != canonical[key] for key in (
                    "service_id", "origin_port_id", "destination_port_id")):
                return False
            for key in ("modeled_cost_usd", "planned_departure", "planned_arrival", "min_transfer_hours"):
                if Decimal(str(leg[key])) != Decimal(canonical[key]):
                    return False
            if "actual_arrival_time" in leg and timestamp(leg["actual_arrival_time"]) != timestamp(actual[leg_id]):
                return False
        return True
