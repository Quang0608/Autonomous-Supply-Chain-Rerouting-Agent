"""Read-only canonical data repositories for Phase 3 and Phase 4."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path

from .neo4j_benchmark import (
    DEFAULT_DATABASE, DEFAULT_URI, VERSION as BENCHMARK_IMPORTER_VERSION,
    _guard_target, audit as audit_benchmark, load_inputs,
)
from .port_metadata import graph_properties, matching_metadata
from .phase3 import load_json
from .supplier import locate_csv


class MaritimeRepositoryError(RuntimeError):
    """The canonical repository cannot be safely used for execution."""


class UnknownEntityError(MaritimeRepositoryError):
    """A requested canonical entity is absent from the verified repository."""


class RepositoryQueryError(MaritimeRepositoryError):
    """A read failed after the repository was opened successfully."""

    def __init__(self, message: str, *, failure_kind: str = "DATABASE_FAILURE"):
        super().__init__(message)
        self.failure_kind = failure_kind


class JsonMaritimeRepository:
    """Offline adapter over the frozen canonical JSON files."""

    backend = "json"

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir).resolve()
        self.dataset_manifest_sha256 = hashlib.sha256((self.data_dir / "dataset_manifest.json").read_bytes()).hexdigest()
        self.canonical_file_sha256 = {
            name: hashlib.sha256((self.data_dir / name).read_bytes()).hexdigest()
            for name in ("ports.json", "services.json", "shipments.json", "route_plans.json")
        }
        self._ports = sorted(load_json(self.data_dir / "ports.json"), key=lambda x: x["port_id"])
        self._services = sorted(load_json(self.data_dir / "services.json"), key=lambda x: x["service_id"])
        self._shipments = sorted(load_json(self.data_dir / "shipments.json"), key=lambda x: x["shipment_id"])
        self._plans = sorted(load_json(self.data_dir / "route_plans.json"), key=lambda x: x["route_plan_id"])
        self._shipment_by_id = {row["shipment_id"]: row for row in self._shipments}
        self._plan_by_id = {row["route_plan_id"]: row for row in self._plans}
        self._service_by_id = {row["service_id"]: row for row in self._services}
        self._port_by_id = {row["port_id"]: row for row in self._ports}
        self._plan_by_shipment = {row["shipment_id"]: row for row in self._plans}
        self._outgoing = {}
        self._incoming = {}
        for service in self._services:
            self._outgoing.setdefault(service["origin_port_id"], []).append(service)
            self._incoming.setdefault(service["destination_port_id"], []).append(service)
        for rows in self._outgoing.values():
            rows.sort(key=lambda item: item["service_id"])
        for rows in self._incoming.values():
            rows.sort(key=lambda item: item["service_id"])
        self.last_investigation = {"mode": "complete_json_cohort"}

    def get_ports(self) -> list[dict]:
        return deepcopy(self._ports)

    def get_port_entity_metadata(self) -> list[dict]:
        return deepcopy(matching_metadata(self._ports))

    def get_services(self) -> list[dict]:
        return deepcopy(self._services)

    def get_investigation_service_context(self, service_id: str) -> dict:
        service = self._service_by_id.get(service_id)
        if service is None:
            raise UnknownEntityError(f"Unknown service ID {service_id}")
        origin_id = service.get("origin_port_id")
        destination_id = service.get("destination_port_id")
        ports = {row["port_id"]: row for row in self._ports}
        origin = ports.get(origin_id)
        destination = ports.get(destination_id)
        if (origin is None or destination is None
                or not any(row["service_id"] == service_id for row in self._outgoing.get(origin_id, []))
                or not any(row["service_id"] == service_id for row in self._incoming.get(destination_id, []))):
            raise MaritimeRepositoryError(f"Service endpoint relationships are not canonical for {service_id}")
        return {"service": deepcopy(service), "origin_port": deepcopy(origin),
                "destination_port": deepcopy(destination),
                "verified_relationships": ["DEPARTS_FROM", "ARRIVES_AT"]}

    def get_investigation_port_context(self, port_id: str) -> dict:
        port = self._port_by_id.get(port_id)
        if port is None:
            raise UnknownEntityError(f"Unknown port ID {port_id}")
        return deepcopy(port)

    def get_shipments(self) -> list[dict]:
        return deepcopy(self._shipments)

    def get_route_plans(self) -> list[dict]:
        return deepcopy(self._plans)

    def get_plans_by_ids(self, plan_ids: set[str]) -> list[dict]:
        return [deepcopy(self._plan_by_id[plan_id]) for plan_id in sorted(plan_ids)
                if plan_id in self._plan_by_id]

    def get_shipment(self, shipment_id: str) -> dict:
        try:
            return deepcopy(self._shipment_by_id[shipment_id])
        except KeyError as exc:
            raise UnknownEntityError(f"Unknown shipment ID {shipment_id}") from exc

    def get_shipment_plan(self, shipment_id: str) -> dict:
        try:
            return deepcopy(self._plan_by_shipment[shipment_id])
        except KeyError as exc:
            raise UnknownEntityError(f"No canonical plan for shipment {shipment_id}") from exc

    def get_investigation_shipment_plan(self, shipment_id: str) -> dict:
        plan = self.get_shipment_plan(shipment_id)
        legs = plan.get("ordered_legs", [])
        return {**plan, "ordered_legs": legs[:33], "investigation_truncated": len(legs) > 32}

    def get_outgoing_services(self, port_id: str) -> list[dict]:
        return deepcopy(self._outgoing.get(port_id, []))

    def get_connected_services(self, port_id: str, direction: str) -> list[dict]:
        if direction == "INBOUND":
            return deepcopy(self._incoming.get(port_id, []))
        if direction == "OUTBOUND":
            return self.get_outgoing_services(port_id)
        if direction != "BOTH":
            raise ValueError("direction must be INBOUND, OUTBOUND, or BOTH")
        rows = {item["service_id"]: item for item in
                (*self._incoming.get(port_id, []), *self._outgoing.get(port_id, []))}
        return deepcopy([rows[key] for key in sorted(rows)])

    def get_plan_summaries(self) -> list[dict]:
        return [{"route_plan_id": row["route_plan_id"],
                 "estimated_arrival": row["estimated_arrival"]}
                for row in sorted(self._plans, key=lambda x: x["route_plan_id"])]

    def get_candidate_affected_plans(self, events: list[dict]) -> set[str]:
        service_ids = {event.get("target_service_id") for event in events
                       if event.get("type") in ("SERVICE_SUSPENSION", "SERVICE_DELAY")}
        port_ids = {event.get("target_port_id") for event in events
                    if event.get("type") == "PORT_CLOSURE" and event.get("affected_operations")}
        return {plan["route_plan_id"] for plan in self._plans
                if any(leg["service_id"] in service_ids
                       or leg["origin_port_id"] in port_ids
                       or leg["destination_port_id"] in port_ids
                       for leg in plan.get("ordered_legs", []))}

    def close(self) -> None:
        return None


class Neo4jMaritimeRepository:
    """Read-only adapter over the verified isolated research_1500 graph."""

    backend = "neo4j"

    def __init__(self, driver, database: str, data_dir: Path, target_identity: dict,
                 preflight_report: dict, manifest_sha256: str, canonical_file_sha256: dict):
        self._driver = driver
        self.database = database
        self.data_dir = Path(data_dir).resolve()
        self.target_identity = target_identity
        self.preflight_report = preflight_report
        self.dataset_manifest_sha256 = manifest_sha256
        self.canonical_file_sha256 = dict(canonical_file_sha256)
        self._cache: dict[str, list[dict]] = {}
        self._outgoing_cache: dict[str, list[dict]] = {}
        self.last_investigation = {"mode": "uninitialized"}

    @classmethod
    def connect(cls, data_dir: Path, uri: str | None = None, database: str | None = None,
                parity_report_path: Path | None = None, upstream_csv: Path | None = None,
                password: str | None = None, username: str | None = None):
        uri = uri or os.getenv("NEO4J_BENCHMARK_URI", DEFAULT_URI)
        database = database or os.getenv("NEO4J_DATABASE", DEFAULT_DATABASE)
        parity_report_path = Path(parity_report_path or
                                  Path(__file__).resolve().parents[2] /
                                  "data/benchmark-results/neo4j_research_1500_parity.json")
        _guard_target(uri, database)

        if not parity_report_path.is_file():
            raise MaritimeRepositoryError(f"Benchmark parity report is missing: {parity_report_path}")
        try:
            report = json.loads(parity_report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise MaritimeRepositoryError(f"Cannot read benchmark parity report: {exc}") from exc

        data_dir = Path(data_dir).resolve()
        if upstream_csv is None:
            upstream_csv = locate_csv(Path(__file__).resolve().parents[2])
        try:
            inputs = load_inputs(data_dir, Path(upstream_csv))
        except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
            raise MaritimeRepositoryError(f"Canonical runtime inputs failed validation: {exc}") from exc
        cls._validate_parity_report(report, inputs, uri, database)

        neo4j_password = password or os.getenv("NEO4J_BENCHMARK_PASSWORD")
        neo4j_username = username or os.getenv("NEO4J_USERNAME", "neo4j")
        if not neo4j_password:
            raise MaritimeRepositoryError("NEO4J_BENCHMARK_PASSWORD must be set for Neo4j mode")
        try:
            from neo4j import GraphDatabase
        except ImportError as exc:
            raise MaritimeRepositoryError("Neo4j mode requires the neo4j Python driver") from exc

        driver = None
        try:
            driver = GraphDatabase.driver(uri, auth=(neo4j_username, neo4j_password))
            driver.verify_connectivity()
            with driver.session(database="system") as session:
                db = session.run(
                    "SHOW DATABASES YIELD name, currentStatus "
                    "WHERE name = $name RETURN name, currentStatus", name=database,
                ).single()
            if not db or db["currentStatus"] != "online":
                raise MaritimeRepositoryError(f"Benchmark database {database!r} is not online")

            # Exhaustive, read-only live parity verification runs before any scenario query.
            live_report = audit_benchmark(driver, database, inputs)
            if live_report["result"] != "PASS" or live_report["mismatch_count"] != 0:
                raise MaritimeRepositoryError(
                    f"Live benchmark parity failed: {live_report['mismatch_count']} mismatch(es)"
                )
            if live_report["database_target"].get("uri") != uri:
                raise MaritimeRepositoryError("Connected Neo4j endpoint does not match benchmark report")
            if live_report["database_target"].get("database") != database:
                raise MaritimeRepositoryError("Connected Neo4j database does not match benchmark report")
            if live_report["database_target"].get("versions") != report["database_target"].get("versions"):
                raise MaritimeRepositoryError("Live Neo4j version differs from the verified benchmark report")
            return cls(driver, database, data_dir, live_report["database_target"], report,
                       inputs["manifest_sha256"], inputs["canonical_sha256"])
        except MaritimeRepositoryError:
            if driver is not None:
                driver.close()
            raise
        except Exception as exc:
            if driver is not None:
                driver.close()
            raise MaritimeRepositoryError(f"Neo4j benchmark preflight failed: {exc}") from exc

    @staticmethod
    def _validate_parity_report(report: dict, inputs: dict, uri: str, database: str) -> None:
        target = report.get("database_target", {})
        dataset = report.get("dataset", {})
        if report.get("report_version") != "1.0" or report.get("task") != "Phase 5.2f-A2 Neo4j canonical parity":
            raise MaritimeRepositoryError("Benchmark parity report has an unsupported schema or task identity")
        if report.get("result") != "PASS" or report.get("mismatch_count") != 0 or report.get("mismatches") != []:
            raise MaritimeRepositoryError("Benchmark parity report is not a zero-mismatch PASS")
        if report.get("importer_version") != BENCHMARK_IMPORTER_VERSION:
            raise MaritimeRepositoryError("Benchmark parity report was produced by an unsupported importer version")
        if target.get("uri") != uri or target.get("database") != database:
            raise MaritimeRepositoryError("Requested Neo4j target differs from the verified parity report")
        if target.get("compose_project") != "maritime-reroute-benchmark" or target.get("container") != "maritime-reroute-benchmark-neo4j":
            raise MaritimeRepositoryError("Parity report does not identify the isolated benchmark Compose target")
        if target.get("volume") != "maritime-reroute-benchmark-data":
            raise MaritimeRepositoryError("Parity report does not identify the isolated benchmark data volume")
        if dataset.get("manifest_sha256") != inputs["manifest_sha256"]:
            raise MaritimeRepositoryError("Benchmark parity report is stale for the current dataset manifest")
        if dataset.get("canonical_file_sha256") != inputs["canonical_sha256"]:
            raise MaritimeRepositoryError("Benchmark parity report is stale for current canonical JSON files")
        if dataset.get("upstream_csv_sha256") != inputs["upstream_sha256"]:
            raise MaritimeRepositoryError("Benchmark parity report is stale for current supplier source data")
        if dataset.get("actual_node_counts") != dataset.get("expected_node_counts"):
            raise MaritimeRepositoryError("Benchmark parity report has noncanonical node scope")
        if dataset.get("actual_relationship_counts") != dataset.get("expected_relationship_counts"):
            raise MaritimeRepositoryError("Benchmark parity report has noncanonical relationship scope")

    def _run(self, query: str, **parameters):
        try:
            with self._driver.session(database=self.database, default_access_mode="READ") as session:
                return session.run(query, parameters, timeout=10).data()
        except Exception as exc:
            identity = f"{type(exc).__name__} {getattr(exc, 'code', '')}".lower()
            failure_kind = "QUERY_TIMEOUT" if "timeout" in identity else "DATABASE_FAILURE"
            raise RepositoryQueryError(f"Neo4j read-only query failed ({failure_kind})", failure_kind=failure_kind) from exc

    @staticmethod
    def _decode_record(value, label: str) -> dict:
        if not isinstance(value, str) or not value:
            raise MaritimeRepositoryError(f"Neo4j {label} node lacks canonical_json")
        try:
            record = json.loads(value)
        except json.JSONDecodeError as exc:
            raise MaritimeRepositoryError(f"Neo4j {label} canonical_json is invalid") from exc
        if not isinstance(record, dict):
            raise MaritimeRepositoryError(f"Neo4j {label} canonical_json is not an object")
        return record

    def _all_records(self, cache_key: str, label: str, order_key: str, query: str) -> list[dict]:
        if cache_key not in self._cache:
            self._cache[cache_key] = [self._decode_record(row["record"], label)
                                      for row in self._run(query)]
            self._cache[cache_key].sort(key=lambda row: row[order_key])
        return deepcopy(self._cache[cache_key])

    def get_ports(self) -> list[dict]:
        return self._all_records("ports", "Port", "port_id",
                                 "MATCH (n:Port) RETURN n.canonical_json AS record ORDER BY n.id")

    def get_port_entity_metadata(self) -> list[dict]:
        if "port_entity_metadata" not in self._cache:
            expected = {row["port_id"]: row for row in matching_metadata(self.get_ports())}
            actual = self._run("MATCH (n:Port) RETURN n.id AS id, "
                               "n{.link_metadata, .link_name, .link_aliases, "
                               ".link_country_code, .link_region} AS metadata ORDER BY n.id")
            rows = []
            for result in actual:
                key = result["id"]
                if key not in expected:
                    continue
                metadata = result["metadata"]
                if any(metadata.get(prop) != value
                       for prop, value in graph_properties(expected[key]).items()):
                    raise MaritimeRepositoryError(f"Missing or stale entity metadata for {key}.")
                rows.append(json.loads(metadata["link_metadata"]))
            if len(rows) != len(expected) or {row["port_id"] for row in rows} != expected.keys():
                raise MaritimeRepositoryError("Port entity metadata coverage differs from the reference.")
            self._cache["port_entity_metadata"] = rows
        return deepcopy(self._cache["port_entity_metadata"])

    def get_services(self) -> list[dict]:
        return self._all_records("services", "ServiceLeg", "service_id",
                                 "MATCH (n:ServiceLeg) RETURN n.canonical_json AS record ORDER BY n.id")

    def get_shipments(self) -> list[dict]:
        return self._all_records("shipments", "Shipment", "shipment_id",
                                 "MATCH (n:Shipment) RETURN n.canonical_json AS record ORDER BY n.id")

    @staticmethod
    def _ordered_plan(plan_json: str, leg_rows: list[dict]) -> dict:
        plan = Neo4jMaritimeRepository._decode_record(plan_json, "RoutePlan")
        legs = []
        for row in leg_rows:
            leg = Neo4jMaritimeRepository._decode_record(row["canonical_json"], "PlannedLeg")
            if row["sequence"] != len(legs) + 1:
                raise MaritimeRepositoryError(f"Plan {plan.get('route_plan_id')} has a gap in leg sequence")
            legs.append(leg)
        if plan.get("ordered_legs") != legs:
            raise MaritimeRepositoryError(f"Plan {plan.get('route_plan_id')} ordered legs disagree with graph sequence")
        plan["ordered_legs"] = legs
        return plan

    def get_route_plans(self) -> list[dict]:
        if "plans" not in self._cache:
            rows = self._run("""
                MATCH (p:RoutePlan)
                OPTIONAL MATCH (p)-[:HAS_LEG]->(l:PlannedLeg)
                WITH p, l ORDER BY p.id, l.sequence
                WITH p, collect(CASE WHEN l IS NULL THEN null ELSE
                    {sequence:l.sequence, canonical_json:l.canonical_json} END) AS legs
                RETURN p.canonical_json AS plan_json, legs ORDER BY p.id
            """)
            self._cache["plans"] = [self._ordered_plan(row["plan_json"], row["legs"])
                                     for row in rows]
        return deepcopy(self._cache["plans"])

    def get_plans_by_ids(self, plan_ids: set[str]) -> list[dict]:
        ids = sorted(plan_ids)
        if not ids:
            return []
        rows = self._run("""
            UNWIND $ids AS plan_id
            MATCH (p:RoutePlan {id:plan_id})
            OPTIONAL MATCH (p)-[:HAS_LEG]->(l:PlannedLeg)
            WITH p, l ORDER BY p.id, l.sequence
            WITH p, collect(CASE WHEN l IS NULL THEN null ELSE
                {sequence:l.sequence, canonical_json:l.canonical_json} END) AS legs
            RETURN p.canonical_json AS plan_json, legs ORDER BY p.id
        """, ids=ids)
        return [self._ordered_plan(row["plan_json"], row["legs"]) for row in rows]

    def get_shipment(self, shipment_id: str) -> dict:
        rows = self._run("MATCH (n:Shipment {id:$id}) RETURN n.canonical_json AS record", id=shipment_id)
        if not rows:
            raise UnknownEntityError(f"Unknown shipment ID {shipment_id}")
        if len(rows) != 1:
            raise MaritimeRepositoryError(f"Expected one canonical Shipment for {shipment_id}; found {len(rows)}")
        return self._decode_record(rows[0]["record"], "Shipment")

    def get_investigation_service_context(self, service_id: str) -> dict:
        rows = self._run("""
            MATCH (s:ServiceLeg {id:$id})
            OPTIONAL MATCH (s)-[:DEPARTS_FROM]->(origin:Port)
            OPTIONAL MATCH (s)-[:ARRIVES_AT]->(destination:Port)
            RETURN s.canonical_json AS service_json,
                   collect(DISTINCT origin.canonical_json) AS origin_jsons,
                   collect(DISTINCT destination.canonical_json) AS destination_jsons,
                   collect(DISTINCT origin.id) AS origin_ids,
                   collect(DISTINCT destination.id) AS destination_ids
        """, id=service_id)
        if not rows or rows[0].get("service_json") is None:
            raise UnknownEntityError(f"Unknown service ID {service_id}")
        if len(rows) != 1:
            raise MaritimeRepositoryError(f"Expected one ServiceLeg for {service_id}; found {len(rows)}")
        row = rows[0]
        service = self._decode_record(row["service_json"], "ServiceLeg")
        origin_ids = [value for value in row.get("origin_ids", []) if value is not None]
        destination_ids = [value for value in row.get("destination_ids", []) if value is not None]
        if (origin_ids != [service.get("origin_port_id")]
                or destination_ids != [service.get("destination_port_id")]
                or len(row.get("origin_jsons", [])) != 1
                or len(row.get("destination_jsons", [])) != 1):
            raise MaritimeRepositoryError(f"Service endpoint relationships are not canonical for {service_id}")
        origin = self._decode_record(row["origin_jsons"][0], "Port")
        destination = self._decode_record(row["destination_jsons"][0], "Port")
        if (origin.get("port_id") != service.get("origin_port_id")
                or destination.get("port_id") != service.get("destination_port_id")):
            raise MaritimeRepositoryError(f"Service endpoint nodes disagree with canonical identity for {service_id}")
        return {"service": service, "origin_port": origin, "destination_port": destination,
                "verified_relationships": ["DEPARTS_FROM", "ARRIVES_AT"]}

    def get_investigation_port_context(self, port_id: str) -> dict:
        rows = self._run("MATCH (p:Port {id:$id}) RETURN p.canonical_json AS record", id=port_id)
        if not rows:
            raise UnknownEntityError(f"Unknown port ID {port_id}")
        if len(rows) != 1:
            raise MaritimeRepositoryError(f"Expected one Port for {port_id}; found {len(rows)}")
        port = self._decode_record(rows[0]["record"], "Port")
        if port.get("port_id") != port_id:
            raise MaritimeRepositoryError(f"Canonical port identity disagrees with graph node {port_id}")
        return port

    def get_shipment_plan(self, shipment_id: str) -> dict:
        rows = self._run("""
            MATCH (s:Shipment {id:$id})-[:HAS_PLAN]->(p:RoutePlan)
            OPTIONAL MATCH (p)-[:HAS_LEG]->(l:PlannedLeg)
            WITH p, l ORDER BY p.id, l.sequence
            WITH p, collect(CASE WHEN l IS NULL THEN null ELSE
                {sequence:l.sequence, canonical_json:l.canonical_json} END) AS legs
            RETURN p.canonical_json AS plan_json, legs ORDER BY p.id
        """, id=shipment_id)
        if not rows:
            raise UnknownEntityError(f"No canonical plan for shipment {shipment_id}")
        if len(rows) != 1:
            raise MaritimeRepositoryError(f"Expected one plan for shipment {shipment_id}; found {len(rows)}")
        return self._ordered_plan(rows[0]["plan_json"], rows[0]["legs"])

    def get_investigation_shipment_plan(self, shipment_id: str) -> dict:
        rows = self._run("""
            MATCH (s:Shipment {id:$id})-[:HAS_PLAN]->(p:RoutePlan)
            OPTIONAL MATCH (p)-[:HAS_LEG]->(l:PlannedLeg)
            WITH p, l ORDER BY l.sequence
            WITH p, l LIMIT $row_limit
            WITH p, collect(CASE WHEN l IS NULL THEN null ELSE
                {sequence:l.sequence, canonical_json:l.canonical_json} END) AS legs
            RETURN p.canonical_json AS plan_json, legs
        """, id=shipment_id, row_limit=33)
        if not rows:
            raise UnknownEntityError(f"No canonical plan for shipment {shipment_id}")
        if len(rows) != 1:
            raise MaritimeRepositoryError(f"Expected one plan for shipment {shipment_id}; found {len(rows)}")
        plan = self._ordered_plan(rows[0]["plan_json"], rows[0]["legs"])
        plan["investigation_truncated"] = len(plan.get("ordered_legs", [])) > 32
        plan["ordered_legs"] = plan.get("ordered_legs", [])[:33]
        return plan

    def get_plan_summaries(self) -> list[dict]:
        return self._run("""
            MATCH (:Shipment)-[:HAS_PLAN]->(p:RoutePlan)
            RETURN p.id AS route_plan_id, p.estimated_arrival AS estimated_arrival
            ORDER BY p.id
        """)

    def get_outgoing_services(self, port_id: str) -> list[dict]:
        if port_id not in self._outgoing_cache:
            rows = self._run("""
                MATCH (s:ServiceLeg)-[:DEPARTS_FROM]->(:Port {id:$port_id})
                RETURN s.canonical_json AS record ORDER BY s.id
            """, port_id=port_id)
            services = [self._decode_record(row["record"], "ServiceLeg") for row in rows]
            if any(row["origin_port_id"] != port_id for row in services):
                raise MaritimeRepositoryError(f"Outgoing service direction mismatch at port {port_id}")
            self._outgoing_cache[port_id] = services
        return deepcopy(self._outgoing_cache[port_id])

    def get_connected_services(self, port_id: str, direction: str) -> list[dict]:
        if direction not in {"INBOUND", "OUTBOUND", "BOTH"}:
            raise ValueError("direction must be INBOUND, OUTBOUND, or BOTH")
        patterns = {
            "INBOUND": "(s:ServiceLeg)-[:ARRIVES_AT]->(p:Port {id:$port_id})",
            "OUTBOUND": "(s:ServiceLeg)-[:DEPARTS_FROM]->(p:Port {id:$port_id})",
            "BOTH": "(s:ServiceLeg)-[:DEPARTS_FROM|ARRIVES_AT]->(p:Port {id:$port_id})",
        }
        query = ("MATCH " + patterns[direction] +
                 " RETURN DISTINCT s.id AS service_id, s.canonical_json AS record "
                 "ORDER BY service_id LIMIT $limit")
        rows = self._run(query, port_id=port_id, limit=101)
        services = [self._decode_record(row["record"], "ServiceLeg") for row in rows]
        return services

    def get_candidate_affected_plans(self, events: list[dict]) -> set[str]:
        service_ids = sorted({event["target_service_id"] for event in events
                              if event["type"] in ("SERVICE_SUSPENSION", "SERVICE_DELAY")})
        port_ids = sorted({event["target_port_id"] for event in events
                           if event["type"] == "PORT_CLOSURE" and event.get("affected_operations")})
        rows = self._run("""
            UNWIND $service_ids AS target_id
            MATCH (:ServiceLeg {id:target_id})<-[:USES_SERVICE]-(:PlannedLeg)<-[:HAS_LEG]-(p:RoutePlan)
            RETURN DISTINCT p.id AS plan_id
            UNION
            UNWIND $port_ids AS target_id
            MATCH (:Port {id:target_id})<-[:DEPARTS_FROM|ARRIVES_AT]-(:ServiceLeg)<-[:USES_SERVICE]-
                  (:PlannedLeg)<-[:HAS_LEG]-(p:RoutePlan)
            RETURN DISTINCT p.id AS plan_id
            ORDER BY plan_id
        """, service_ids=service_ids, port_ids=port_ids)
        return {row["plan_id"] for row in rows}

    def close(self) -> None:
        self._driver.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()


def open_maritime_repository(backend: str, data_dir: Path, uri: str | None = None,
                             database: str | None = None, parity_report_path: Path | None = None):
    if backend == "json":
        return JsonMaritimeRepository(data_dir)
    if backend == "neo4j":
        return Neo4jMaritimeRepository.connect(
            data_dir, uri=uri, database=database, parity_report_path=parity_report_path)
    raise ValueError(f"unsupported maritime repository backend: {backend}")
