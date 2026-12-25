"""Conservative lexical linking against canonical operational entities."""
from collections import defaultdict
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from itertools import product
import re
import unicodedata


def normalize(value):
    return " ".join(unicodedata.normalize("NFKC", value or "").casefold().split())


def geography_key(value):
    value = normalize(value).replace("(the)", "").replace("-", " ")
    return {"south eastern asia": "southeast asia", "viet nam": "vietnam",
            "united states of america": "united states"}.get(value.strip(), value.strip())


@dataclass(frozen=True)
class LinkResult:
    outcome: str
    candidates: list[dict]
    canonical_id: str | None = None
    reason: str | None = None

    def evidence(self):
        return asdict(self)


class EntityLinker:
    def __init__(self, ports, services, metadata=(), *, aliases=True, fuzzy=True,
                 geography=True, min_score=84, candidate_limit=5):
        if not 0 <= min_score <= 100 or candidate_limit < 1:
            raise ValueError("Invalid entity retrieval settings.")
        self.ports = {row["port_id"]: dict(row) for row in ports}
        self.services = {row["service_id"]: row for row in services}
        for row in metadata:
            if row["port_id"] in self.ports:
                self.ports[row["port_id"]].update(row)
        self.port_ids = {normalize(k): k for k in self.ports}
        self.service_ids = {normalize(k): k for k in self.services}
        self.port_names = defaultdict(dict)
        self.service_names = defaultdict(list)
        self.routes = defaultdict(list)
        self.fuzzy, self.geography = fuzzy, geography
        self.min_score, self.limit = min_score, candidate_limit
        for key, row in self.ports.items():
            name = normalize(row.get("name"))
            if name:
                self.port_names[name][key] = "EXACT_NAME"
            if aliases:
                for alias in row.get("aliases", []):
                    self.port_names[normalize(alias)].setdefault(key, "EXACT_ALIAS")
        for key, row in self.services.items():
            if row.get("name"):
                self.service_names[normalize(row["name"])].append(key)
            self.routes[row.get("origin_port_id"), row.get("destination_port_id")].append(key)

    def _port_candidate(self, key, method, score=100.0):
        row = self.ports[key]
        return {"port_id": key, "name": row.get("name"), "method": method, "score": score,
                **{field: row.get(field) for field in ("country", "country_code", "region")}}

    def _context_matches(self, key, country, region):
        row = self.ports[key]
        if country and geography_key(country) not in {
            geography_key(row.get("country")), geography_key(row.get("country_code"))
        }:
            return False
        return not region or geography_key(region) in {
            geography_key(value) for value in (row.get("region"), *row.get("broader_regions", []))
        }

    @staticmethod
    def _exact_result(candidates, id_field):
        if len(candidates) == 1:
            return LinkResult("RESOLVED", candidates, candidates[0][id_field])
        return LinkResult("AMBIGUOUS" if candidates else "NOT_FOUND", candidates)

    def port(self, mention=None, *, entity_id=None, country=None, region=None, location_type=None):
        query = normalize(mention)
        if location_type == "TERMINAL" or "terminal" in query.split():
            return LinkResult("NOT_FOUND", [], reason="TERMINAL_UNSUPPORTED")
        supplied = self.port_ids.get(normalize(entity_id))
        if entity_id and not supplied:
            return LinkResult("NOT_FOUND", [], reason="UNKNOWN_ID")

        # A model may put both a name and an identifier in one mention. Resolve
        # the two parts independently against KG-backed names/aliases and IDs,
        # then require them to agree. The parenthetical text is deliberately
        # not trusted as an ID unless it is present in the canonical ID index.
        compound = re.fullmatch(r"(.+?)\s*\(([^()]*)\)", query)
        if compound:
            left, right = (part.strip() for part in compound.groups())
            left_id = self.port_ids.get(left.removeprefix("port "))
            right_id = self.port_ids.get(right.removeprefix("port "))
            if left_id or right_id:
                embedded_id = left_id or right_id
                name_part = right if left_id else left
                name_matches = self.port_names.get(name_part, {})
                if not name_matches:
                    return LinkResult("AMBIGUOUS", [self._port_candidate(embedded_id, "EXACT_ID")],
                                      reason="COMPOUND_NAME_UNVERIFIED")
                if embedded_id not in name_matches:
                    candidates = {embedded_id: "EXACT_ID", **name_matches}
                    return LinkResult("AMBIGUOUS", [self._port_candidate(k, m)
                                                     for k, m in sorted(candidates.items())],
                                      reason="ID_MENTION_CONFLICT")
                if supplied and supplied != embedded_id:
                    return LinkResult("AMBIGUOUS", [self._port_candidate(embedded_id, "EXACT_ID"),
                                                     self._port_candidate(supplied, "EXACT_ID")],
                                      reason="ID_MENTION_CONFLICT")
                candidate = self._port_candidate(embedded_id, "COMPOUND_EXACT")
                if self.geography and not self._context_matches(embedded_id, country, region):
                    return LinkResult("AMBIGUOUS", [candidate], reason="GEOGRAPHIC_CONFLICT")
                return LinkResult("RESOLVED", [candidate], embedded_id)
            # A known name paired with an unknown parenthetical identifier is
            # unresolved, not an invitation to silently discard that identifier.
            known_left = self.port_names.get(left, {})
            known_right = self.port_names.get(right, {})
            known_name = known_left or known_right
            if known_name:
                candidates = [self._port_candidate(k, m) for k, m in sorted(known_name.items())]
                return LinkResult("NOT_FOUND", candidates, reason="UNKNOWN_ID")
        code = query.removeprefix("port ")
        key = self.port_ids.get(code)
        matches = {key: "EXACT_ID"} if key else self.port_names.get(query, {})
        if not matches and not query and supplied:
            matches = {supplied: "EXACT_ID"}
        if supplied and matches and supplied not in matches:
            candidates = [self._port_candidate(k, m) for k, m in sorted(matches.items())]
            return LinkResult("AMBIGUOUS", candidates, reason="ID_MENTION_CONFLICT")
        if matches:
            candidates = [self._port_candidate(k, m) for k, m in sorted(matches.items())]
            filtered = candidates if not self.geography else [
                row for row in candidates if self._context_matches(row["port_id"], country, region)
            ]
            if not filtered or (supplied and supplied not in {row["port_id"] for row in filtered}):
                return LinkResult("AMBIGUOUS", candidates, reason="GEOGRAPHIC_CONFLICT")
            if supplied:
                filtered = [row for row in filtered if row["port_id"] == supplied]
            return self._exact_result(filtered, "port_id")
        if not query or not self.fuzzy:
            return LinkResult("NOT_FOUND", [])
        # Scores express spelling similarity only. Even one candidate requires confirmation.
        search = query.removeprefix("port of ").removeprefix("port ").removesuffix(" port")
        if len(search) < 4 or not all(part.isalpha() for part in search.split()):
            return LinkResult("NOT_FOUND", [])
        scores = {}
        matcher = SequenceMatcher(None, "", search, autojunk=False)
        for name, keys in self.port_names.items():
            matcher.set_seq1(name)
            if matcher.quick_ratio() * 100 < self.min_score:
                continue
            score = matcher.ratio() * 100
            if score >= self.min_score:
                for candidate_key in keys:
                    if not self.geography or self._context_matches(candidate_key, country, region):
                        scores[candidate_key] = max(score, scores.get(candidate_key, 0))
        ranked = sorted(scores, key=lambda k: (-scores[k], k))[:self.limit]
        candidates = [self._port_candidate(k, "FUZZY", round(scores[k], 2)) for k in ranked]
        return LinkResult("AMBIGUOUS" if candidates else "NOT_FOUND", candidates,
                          reason="FUZZY_CONFIRMATION" if candidates else None)

    def service(self, mention=None, *, entity_id=None, country=None, region=None, location_type=None):
        query = normalize(mention)
        if location_type == "TERMINAL":
            return LinkResult("NOT_FOUND", [], reason="TERMINAL_UNSUPPORTED")
        supplied = self.service_ids.get(normalize(entity_id))
        if entity_id and not supplied:
            return LinkResult("NOT_FOUND", [], reason="UNKNOWN_ID")
        code = self.service_ids.get(query.removeprefix("service "))
        method = "EXACT_ID" if code or not query else "EXACT_NAME"
        keys = [code] if code else self.service_names.get(query, [])
        if not query and supplied:
            keys = [supplied]
        uncertain_route = False
        if not keys:
            route = re.sub(r"^(?:service (?:for the route )?from |route from |from )", "", query)
            endpoints = re.split(r"\s+to\s+|\s*(?:→|->)\s*", route, maxsplit=1)
            if len(endpoints) == 2:
                origin, destination = (self.port(part) for part in endpoints)
                if origin.canonical_id and destination.canonical_id:
                    keys = self.routes[origin.canonical_id, destination.canonical_id]
                    method = "EXACT_ROUTE"
                elif origin.candidates and destination.candidates:
                    pairs = product(origin.candidates[:self.limit], destination.candidates[:self.limit])
                    keys = {key for left, right in pairs
                            for key in self.routes[left["port_id"], right["port_id"]]}
                    uncertain_route = bool(keys)
                    method = "ROUTE_CONFIRMATION"
        candidates = []
        for key in sorted(keys):
            service = self.services[key]
            origin = self.ports.get(service.get("origin_port_id"), {})
            destination = self.ports.get(service.get("destination_port_id"), {})
            candidates.append({"service_id": key, "name": service.get("name") or key,
                               "method": method, "score": None if uncertain_route else 100.0,
                               "origin_port_id": origin.get("port_id"), "origin_country": origin.get("country"),
                               "destination_port_id": destination.get("port_id"),
                               "destination_country": destination.get("country")})
        if supplied and keys and supplied not in keys:
            return LinkResult("AMBIGUOUS", candidates, reason="ID_MENTION_CONFLICT")
        if supplied:
            candidates = [row for row in candidates if row["service_id"] == supplied]
        if self.geography and (country or region) and candidates:
            filtered = [row for row in candidates if any(
                self._context_matches(key, country, region)
                for key in (row["origin_port_id"], row["destination_port_id"]) if key in self.ports
            )]
            if not filtered:
                return LinkResult("AMBIGUOUS", candidates, reason="GEOGRAPHIC_CONFLICT")
            if len(candidates) > 1 and not supplied:
                return LinkResult("AMBIGUOUS", filtered, reason="ROUTE_CONFIRMATION")
            candidates = filtered
        if uncertain_route:
            return LinkResult("AMBIGUOUS", candidates, reason="ROUTE_CONFIRMATION")
        return self._exact_result(candidates, "service_id")
