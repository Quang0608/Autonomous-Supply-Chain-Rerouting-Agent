"""Isolated, reproducible import and parity audit for research_1500 in Neo4j."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from importlib.metadata import PackageNotFoundError, version as package_version
import json
import os
from pathlib import Path

from .port_metadata import LINK_PROPERTIES, enrich_ports
from urllib.parse import urlparse

from .supplier import read_edges

VERSION = "phase5.2f-A2-neo4j-benchmark-1.0.0"
DEFAULT_URI = "bolt://127.0.0.1:7688"
DEFAULT_DATABASE = "neo4j"
PROJECT_NAME = "maritime-reroute-benchmark"
CONTAINER_NAME = "maritime-reroute-benchmark-neo4j"
VOLUME_NAME = "maritime-reroute-benchmark-data"
CANONICAL_FILES = ("ports.json", "services.json", "shipments.json", "route_plans.json")
CONSTRAINTS = (
    ("company_name", "Company", "name"),
    ("country_name", "Country", "name"),
    ("port_id", "Port", "id"),
    ("service_id", "ServiceLeg", "id"),
    ("shipment_id", "Shipment", "id"),
    ("plan_id", "RoutePlan", "id"),
    ("leg_id", "PlannedLeg", "id"),
)


class BenchmarkInputError(ValueError):
    pass


def _json_text(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def stable_edge_id(row: dict) -> str:
    fields = ("Supplier", "Customer", "Supplier Country", "Customer Country",
              "Supplier Industry", "Customer Industry")
    payload = json.dumps([row[k] for k in fields], ensure_ascii=False, separators=(",", ":"))
    return "EDGE-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def canonical_node_properties(record: dict, primary_key: str) -> dict:
    """Store all source values, encoding nested JSON values without coercion."""
    props = {"id": record[primary_key]}
    for key, value in record.items():
        if isinstance(value, dict) or key == "ordered_legs":
            props[f"{key}_json"] = _json_text(value)
        elif value is not None:
            props[key] = value
    props["canonical_json"] = _json_text(record)
    return props


def leg_properties(plan_id: str, sequence: int, leg: dict) -> dict:
    record = dict(leg)
    record.setdefault("sequence", sequence)
    return canonical_node_properties(record, "service_id") | {
        "id": f"{plan_id}:L{sequence}",
        "plan_id": plan_id,
        "service_id": leg["service_id"],
        "sequence": sequence,
        "origin_port_id": leg["origin_port_id"],
        "destination_port_id": leg["destination_port_id"],
        "planned_departure": leg["planned_departure"],
        "planned_arrival": leg["planned_arrival"],
        "min_transfer_hours": leg.get("min_transfer_hours"),
        "modeled_cost_usd": leg["modeled_cost_usd"],
        # Backwards-compatible aliases used by existing graph queries.
        "depart_day": leg["planned_departure"],
        "arrive_day": leg["planned_arrival"],
        "cost_usd": leg["modeled_cost_usd"],
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_inputs(data_dir: Path, upstream_csv: Path) -> dict:
    data_dir = Path(data_dir).resolve()
    upstream_csv = Path(upstream_csv).resolve()
    manifest_path = data_dir / "dataset_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("validation_status") != "passed":
        raise BenchmarkInputError("Canonical dataset manifest is not marked passed")

    datasets = {name: json.loads((data_dir / name).read_text(encoding="utf-8"))
                for name in CANONICAL_FILES}
    hashes = {name: _sha256(data_dir / name) for name in CANONICAL_FILES}
    if hashes != manifest.get("canonical_file_sha256"):
        raise BenchmarkInputError("Canonical input hashes do not match dataset_manifest.json")

    ports, services = datasets["ports.json"], datasets["services.json"]
    shipments, plans = datasets["shipments.json"], datasets["route_plans.json"]
    observed_counts = {
        "ports": len(ports), "services": len(services), "shipments": len(shipments),
        "plans": len(plans), "planned_legs": sum(len(p.get("ordered_legs", [])) for p in plans),
    }
    expected_counts = manifest.get("counts", {})
    manifest_count_mapping = {
        "total_services": "services", "total_shipments": "shipments",
        "total_plans": "plans", "total_legs": "planned_legs",
    }
    for manifest_key, observed_key in manifest_count_mapping.items():
        if expected_counts.get(manifest_key) != observed_counts[observed_key]:
            raise BenchmarkInputError(f"Manifest count mismatch for {manifest_key}")
    exact_expected = {"ports": 6779, "services": 122, "shipments": 1500,
                      "plans": 1500, "planned_legs": 2936}
    if observed_counts != exact_expected:
        raise BenchmarkInputError(f"Unexpected research_1500 record counts: {observed_counts}")

    upstream_hash = _sha256(upstream_csv)
    provenance_hashes = [s.get("provenance", {}).get("upstream_csv_sha256") for s in shipments]
    if any(value != upstream_hash for value in provenance_hashes):
        raise BenchmarkInputError("Upstream supplier CSV hash does not match shipment provenance")
    raw_edges = read_edges(upstream_csv)
    edges_by_id = {stable_edge_id(edge): edge for edge in raw_edges}
    if len(edges_by_id) != len(raw_edges):
        raise BenchmarkInputError("Supplier source contains duplicate stable edge IDs")
    for shipment in shipments:
        source = edges_by_id.get(shipment.get("supplier_edge_id"))
        if not source:
            raise BenchmarkInputError(f"Missing source supplier edge {shipment.get('supplier_edge_id')}")
        expected = (source["Supplier"], source["Customer"], source["Supplier Country"], source["Customer Country"])
        actual = (shipment.get("supplier"), shipment.get("customer"), shipment.get("supplier_country"), shipment.get("customer_country"))
        if actual != expected:
            raise BenchmarkInputError(f"Supplier source mismatch for {shipment['shipment_id']}")

    port_ids = [p["port_id"] for p in ports]
    service_ids = [s["service_id"] for s in services]
    shipment_ids = [s["shipment_id"] for s in shipments]
    plan_ids = [p["route_plan_id"] for p in plans]
    for label, ids in (("port", port_ids), ("service", service_ids), ("shipment", shipment_ids), ("plan", plan_ids)):
        if len(ids) != len(set(ids)):
            raise BenchmarkInputError(f"Duplicate canonical {label} IDs")
    if set(shipment_ids) != {p["shipment_id"] for p in plans}:
        raise BenchmarkInputError("Route plan and shipment IDs are not a one-to-one set")
    services_by_id = {s["service_id"]: s for s in services}
    ports_set = set(port_ids)
    for service in services:
        if service["origin_port_id"] not in ports_set or service["destination_port_id"] not in ports_set:
            raise BenchmarkInputError(f"Service has an unknown port: {service['service_id']}")
    for plan in plans:
        for leg in plan.get("ordered_legs", []):
            service = services_by_id.get(leg["service_id"])
            if not service or (leg["origin_port_id"], leg["destination_port_id"]) != (service["origin_port_id"], service["destination_port_id"]):
                raise BenchmarkInputError(f"Invalid directed service in plan {plan['route_plan_id']}")

    return {
        "data_dir": data_dir, "upstream_csv": upstream_csv, "manifest": manifest,
        "manifest_sha256": _sha256(manifest_path), "canonical_sha256": hashes,
        "upstream_sha256": upstream_hash, "datasets": datasets,
        "edges": raw_edges, "edge_by_id": edges_by_id,
    }


def _records(tx, label: str) -> dict:
    rows = tx.run(f"MATCH (n:{label}) RETURN properties(n) AS props")
    result = {}
    for record in rows:
        props = record["props"]
        if label == "Port":
            props = {key: value for key, value in props.items() if key not in LINK_PROPERTIES}
        key = props.get("id", props.get("name"))
        result[key] = props
    return result


def _relationships(tx, query: str) -> set[tuple]:
    return {tuple(row) for row in tx.run(query).values()}


def _typed_equal(left, right) -> bool:
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(_typed_equal(left[k], right[k]) for k in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(_typed_equal(a, b) for a, b in zip(left, right))
    return left == right


def _compare_properties(kind: str, expected: dict, actual: dict) -> list[dict]:
    mismatches = []
    for key in sorted(set(expected) | set(actual)):
        if key not in expected:
            mismatches.append({"kind": kind, "id": None, "field": key, "issue": "unexpected_property"})
            continue
        if key not in actual:
            mismatches.append({"kind": kind, "id": expected.get("id"), "field": key, "issue": "missing_property"})
            continue
        if not _typed_equal(expected[key], actual[key]):
            mismatches.append({"kind": kind, "id": expected.get("id"), "field": key,
                               "issue": "value_or_type_mismatch", "expected": expected[key], "actual": actual[key]})
    return mismatches


def _compare_id_records(kind: str, expected: dict, actual: dict) -> list[dict]:
    mismatches = []
    for missing in sorted(set(expected) - set(actual)):
        mismatches.append({"kind": kind, "id": missing, "issue": "missing_record"})
    for extra in sorted(set(actual) - set(expected)):
        mismatches.append({"kind": kind, "id": extra, "issue": "unexpected_record"})
    for key in sorted(set(expected) & set(actual)):
        mismatches.extend(_compare_properties(kind, expected[key], actual[key]))
    return mismatches


def _expected_graph(inputs: dict) -> dict:
    data = inputs["datasets"]
    ports, services = data["ports.json"], data["services.json"]
    shipments, plans = data["shipments.json"], data["route_plans.json"]
    companies, company_countries, company_industries, countries = {}, set(), {}, set()
    supply_edges = set()
    for edge in inputs["edges"]:
        supplier, customer = edge["Supplier"], edge["Customer"]
        country_s, country_c = edge["Supplier Country"], edge["Customer Country"]
        countries.update((country_s, country_c))
        company_countries.update(((supplier, country_s), (customer, country_c)))
        company_industries.setdefault(supplier, edge["Supplier Industry"])
        company_industries.setdefault(customer, edge["Customer Industry"])
        supply_edges.add((stable_edge_id(edge), supplier, customer))
    companies = {name: {"name": name, "industry": industry}
                 for name, industry in company_industries.items()}
    country_records = {name: {"name": name} for name in countries}

    def canon_map(rows, key):
        return {x[key]: canonical_node_properties(x, key) for x in rows}

    legs = {}
    service_for_leg = {}
    plan_legs = set()
    shipment_plan = set()
    for plan in plans:
        pid = plan["route_plan_id"]
        shipment_plan.add((plan["shipment_id"], pid))
        for sequence, leg in enumerate(plan.get("ordered_legs", []), 1):
            leg_id = f"{pid}:L{sequence}"
            legs[leg_id] = leg_properties(pid, sequence, leg)
            service_for_leg[leg_id] = leg["service_id"]
            plan_legs.add((pid, leg_id))

    relationships = {
        "suppliesTo": supply_edges,
        "locatedIn": company_countries,
        "DEPARTS_FROM": {(s["service_id"], s["origin_port_id"]) for s in services},
        "ARRIVES_AT": {(s["service_id"], s["destination_port_id"]) for s in services},
        "ORIGINATES": {(s["supplier"], s["shipment_id"]) for s in shipments},
        "DELIVERED_TO": {(s["shipment_id"], s["customer"]) for s in shipments},
        "ORIGIN_PORT": {(s["shipment_id"], s["origin_port_id"]) for s in shipments},
        "DESTINATION_PORT": {(s["shipment_id"], s["destination_port_id"]) for s in shipments},
        "HAS_PLAN": shipment_plan,
        "HAS_LEG": plan_legs,
        "USES_SERVICE": {(leg_id, service_id) for leg_id, service_id in service_for_leg.items()},
    }
    records = {
        "Company": companies, "Country": country_records,
        "Port": canon_map(ports, "port_id"), "ServiceLeg": canon_map(services, "service_id"),
        "Shipment": canon_map(shipments, "shipment_id"), "RoutePlan": canon_map(plans, "route_plan_id"),
        "PlannedLeg": legs,
    }
    counts = {label: len(rows) for label, rows in records.items()}
    rel_counts = {name: len(rows) for name, rows in relationships.items()}
    return {"records": records, "relationships": relationships,
            "counts": counts, "relationship_counts": rel_counts}


def _database_facts(driver, database: str) -> dict:
    with driver.session(database="system") as system_session:
        database_row = system_session.run(
            "SHOW DATABASES YIELD name, currentStatus "
            "WHERE name = $name RETURN name, currentStatus",
            name=database,
        ).single()
    if not database_row:
        raise RuntimeError(f"Neo4j database {database!r} was not found")
    with driver.session(database=database) as session:
        session.run("RETURN 1 AS connected").consume()
        components = session.run("CALL dbms.components() YIELD name, versions, edition RETURN name, versions, edition").single().data()
        labels = {row[0]: row[1] for row in session.run(
            "MATCH (n) UNWIND labels(n) AS label RETURN label, count(*) AS count").values()}
        node_label_sets = {"|".join(sorted(row[0])): row[1] for row in session.run(
            "MATCH (n) RETURN labels(n), count(*) AS count").values()}
        rel_counts = {row[0]: row[1] for row in session.run(
            "MATCH ()-[r]->() RETURN type(r), count(*) AS count").values()}
        rel_property_keys = {}
        for row in session.run(
            "MATCH ()-[r]->() RETURN type(r), keys(r), count(*) AS count").values():
            rel_property_keys.setdefault(row[0], []).append({"keys": sorted(row[1]), "count": row[2]})
        constraints = session.run(
            "SHOW CONSTRAINTS YIELD name, type, labelsOrTypes, properties "
            "RETURN name, type, labelsOrTypes, properties ORDER BY name").data()
        indexes = session.run(
            "SHOW INDEXES YIELD name, type, state, entityType, labelsOrTypes, properties "
            "RETURN name, type, state, entityType, labelsOrTypes, properties ORDER BY name").data()
    return {"database": database_row["name"], "database_status": database_row["currentStatus"], "components": components,
            "node_counts": labels, "node_label_sets": node_label_sets,
            "relationship_counts": rel_counts, "relationship_property_keys": rel_property_keys,
            "constraints": constraints, "indexes": indexes}


def audit(driver, database: str, inputs: dict) -> dict:
    expected = _expected_graph(inputs)
    facts = _database_facts(driver, database)
    mismatches: list[dict] = []
    for label in sorted(set(expected["counts"]) | set(facts["node_counts"])):
        want, got = expected["counts"].get(label, 0), facts["node_counts"].get(label, 0)
        if want != got:
            mismatches.append({"kind": "node_count", "label": label, "expected": want, "actual": got})
    for rel in sorted(set(expected["relationship_counts"]) | set(facts["relationship_counts"])):
        want, got = expected["relationship_counts"].get(rel, 0), facts["relationship_counts"].get(rel, 0)
        if want != got:
            mismatches.append({"kind": "relationship_count", "relationship": rel,
                               "expected": want, "actual": got})

    expected_label_sets = {label: count for label, count in expected["counts"].items()}
    if facts["node_label_sets"] != expected_label_sets:
        mismatches.append({"kind": "node_label_sets", "expected": expected_label_sets,
                           "actual": facts["node_label_sets"]})

    expected_constraints = {(name, "UNIQUENESS", (label,), (field,)) for name, label, field in CONSTRAINTS}
    actual_constraints = {(row["name"], row["type"], tuple(row["labelsOrTypes"]), tuple(row["properties"]))
                          for row in facts["constraints"]}
    for spec in sorted(expected_constraints - actual_constraints):
        mismatches.append({"kind": "schema", "issue": "missing_or_mismatched_unique_constraint",
                           "name": spec[0], "labels": list(spec[2]), "properties": list(spec[3])})
    for spec in sorted(actual_constraints - expected_constraints):
        mismatches.append({"kind": "schema", "issue": "unexpected_constraint", "name": spec[0]})
    for name, label, field in CONSTRAINTS:
        index = next((row for row in facts["indexes"] if row["name"] == name), None)
        if not index or (index["type"], index["state"], index["entityType"],
                         tuple(index["labelsOrTypes"] or ()), tuple(index["properties"] or ())) != (
                "RANGE", "ONLINE", "NODE", (label,), (field,)):
            mismatches.append({"kind": "schema", "issue": "missing_or_mismatched_constraint_index", "name": name})

    expected_rel_property_keys = {name: [{"keys": ["edge_id"], "count": count}]
                                  if name == "suppliesTo" else [{"keys": [], "count": count}]
                                  for name, count in expected["relationship_counts"].items()}
    if facts["relationship_property_keys"] != expected_rel_property_keys:
        mismatches.append({"kind": "relationship_properties", "issue": "unexpected_property_keys",
                           "expected": expected_rel_property_keys,
                           "actual": facts["relationship_property_keys"]})

    with driver.session(database=database) as session:
        for label, wanted in expected["records"].items():
            actual = _records(session, label)
            mismatches.extend(_compare_id_records(label, wanted, actual))

        relationship_queries = {
            "suppliesTo": "MATCH (a:Company)-[r:suppliesTo]->(b:Company) RETURN r.edge_id, a.name, b.name",
            "locatedIn": "MATCH (a:Company)-[:locatedIn]->(b:Country) RETURN a.name, b.name",
            "DEPARTS_FROM": "MATCH (s:ServiceLeg)-[:DEPARTS_FROM]->(p:Port) RETURN s.id, p.id",
            "ARRIVES_AT": "MATCH (s:ServiceLeg)-[:ARRIVES_AT]->(p:Port) RETURN s.id, p.id",
            "ORIGINATES": "MATCH (a:Company)-[:ORIGINATES]->(s:Shipment) RETURN a.name, s.id",
            "DELIVERED_TO": "MATCH (s:Shipment)-[:DELIVERED_TO]->(a:Company) RETURN s.id, a.name",
            "ORIGIN_PORT": "MATCH (s:Shipment)-[:ORIGIN_PORT]->(p:Port) RETURN s.id, p.id",
            "DESTINATION_PORT": "MATCH (s:Shipment)-[:DESTINATION_PORT]->(p:Port) RETURN s.id, p.id",
            "HAS_PLAN": "MATCH (s:Shipment)-[:HAS_PLAN]->(p:RoutePlan) RETURN s.id, p.id",
            "HAS_LEG": "MATCH (p:RoutePlan)-[:HAS_LEG]->(l:PlannedLeg) RETURN p.id, l.id",
            "USES_SERVICE": "MATCH (l:PlannedLeg)-[:USES_SERVICE]->(s:ServiceLeg) RETURN l.id, s.id",
        }
        for rel, query in relationship_queries.items():
            actual = _relationships(session, query)
            wanted = expected["relationships"][rel]
            for item in sorted(wanted - actual, key=repr):
                mismatches.append({"kind": "relationship", "relationship": rel,
                                   "issue": "missing_relationship", "key": list(item)})
            for item in sorted(actual - wanted, key=repr):
                mismatches.append({"kind": "relationship", "relationship": rel,
                                   "issue": "unexpected_relationship", "key": list(item)})

    try:
        python_driver_version = package_version("neo4j")
    except PackageNotFoundError:
        python_driver_version = None
    return {
        "report_version": "1.0", "task": "Phase 5.2f-A2 Neo4j canonical parity",
        "audited_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "result": "PASS" if not mismatches else "FAIL", "mismatch_count": len(mismatches),
        "mismatches": mismatches,
        "importer_version": VERSION,
        "neo4j_python_driver_version": python_driver_version,
        "database_target": {"uri": DEFAULT_URI, "database": database,
                            "compose_project": PROJECT_NAME, "container": CONTAINER_NAME,
                            "volume": VOLUME_NAME, **facts["components"]},
        "neo4j_facts": facts,
        "dataset": {"directory": str(inputs["data_dir"]),
                    "manifest_sha256": inputs["manifest_sha256"],
                    "canonical_file_sha256": inputs["canonical_sha256"],
                    "upstream_csv_sha256": inputs["upstream_sha256"],
                    "canonical_counts": inputs["manifest"]["counts"],
                    "expected_node_counts": expected["counts"],
                    "expected_relationship_counts": expected["relationship_counts"],
                    "actual_node_counts": facts["node_counts"],
                    "actual_relationship_counts": facts["relationship_counts"]},
    }


def _guard_target(uri: str, database: str) -> None:
    parsed = urlparse(uri)
    if parsed.scheme not in {"bolt", "neo4j"} or parsed.hostname not in {"127.0.0.1", "localhost"} or parsed.port != 7688:
        raise ValueError(f"Refusing non-benchmark Neo4j target {uri!r}; expected local port 7688")
    if database != DEFAULT_DATABASE:
        raise ValueError(f"Refusing database {database!r}; expected {DEFAULT_DATABASE!r}")


def _import_rows(session, inputs: dict) -> None:
    for name, label, field in CONSTRAINTS:
        session.run(f"CREATE CONSTRAINT {name} IF NOT EXISTS FOR (n:{label}) REQUIRE n.{field} IS UNIQUE").consume()
    edges = []
    for row in inputs["edges"]:
        edges.append({
            "supplier": row["Supplier"], "customer": row["Customer"],
            "supplier_country": row["Supplier Country"], "customer_country": row["Customer Country"],
            "supplier_industry": row["Supplier Industry"], "customer_industry": row["Customer Industry"],
            "edge_id": stable_edge_id(row),
        })
    for start in range(0, len(edges), 500):
        session.run("""
            UNWIND $rows AS r
            MERGE (s:Company {name:r.supplier}) ON CREATE SET s.industry=r.supplier_industry
            MERGE (c:Company {name:r.customer}) ON CREATE SET c.industry=r.customer_industry
            MERGE (sc:Country {name:r.supplier_country})
            MERGE (cc:Country {name:r.customer_country})
            MERGE (s)-[:locatedIn]->(sc)
            MERGE (c)-[:locatedIn]->(cc)
            MERGE (s)-[e:suppliesTo]->(c) SET e.edge_id=r.edge_id
        """, rows=edges[start:start+500]).consume()

    data = inputs["datasets"]
    port_rows = [canonical_node_properties(x, "port_id") for x in data["ports.json"]]
    service_rows = [canonical_node_properties(x, "service_id") for x in data["services.json"]]
    shipment_rows = [
        {"record": canonical_node_properties(x, "shipment_id"), "supplier": x["supplier"],
         "customer": x["customer"], "origin": x["origin_port_id"], "destination": x["destination_port_id"]}
        for x in data["shipments.json"]
    ]
    plan_rows = [
        {"record": canonical_node_properties(x, "route_plan_id"), "shipment_id": x["shipment_id"]}
        for x in data["route_plans.json"]
    ]
    leg_rows = []
    for plan in data["route_plans.json"]:
        for sequence, leg in enumerate(plan.get("ordered_legs", []), 1):
            leg_rows.append({"record": leg_properties(plan["route_plan_id"], sequence, leg),
                             "plan_id": plan["route_plan_id"], "service_id": leg["service_id"]})

    for label, rows in (("Port", port_rows), ("ServiceLeg", service_rows)):
        for start in range(0, len(rows), 500):
            group = rows[start:start+500]
            if label == "Port":
                session.run("UNWIND $rows AS r MERGE (n:Port {id:r.id}) SET n += r", rows=group).consume()
            else:
                session.run("""
                    UNWIND $rows AS r
                    MATCH (o:Port {id:r.origin_port_id}) MATCH (d:Port {id:r.destination_port_id})
                    MERGE (n:ServiceLeg {id:r.id}) SET n += r
                    MERGE (n)-[:DEPARTS_FROM]->(o) MERGE (n)-[:ARRIVES_AT]->(d)
                """, rows=group).consume()
    for start in range(0, len(shipment_rows), 500):
        session.run("""
            UNWIND $rows AS r
            MATCH (supplier:Company {name:r.supplier}) MATCH (customer:Company {name:r.customer})
            MATCH (o:Port {id:r.origin}) MATCH (d:Port {id:r.destination})
            MERGE (n:Shipment {id:r.record.id}) SET n += r.record
            MERGE (supplier)-[:ORIGINATES]->(n) MERGE (n)-[:DELIVERED_TO]->(customer)
            MERGE (n)-[:ORIGIN_PORT]->(o) MERGE (n)-[:DESTINATION_PORT]->(d)
        """, rows=shipment_rows[start:start+500]).consume()
    for start in range(0, len(plan_rows), 500):
        session.run("""
            UNWIND $rows AS r MATCH (s:Shipment {id:r.shipment_id})
            MERGE (n:RoutePlan {id:r.record.id}) SET n += r.record
            MERGE (s)-[:HAS_PLAN]->(n)
        """, rows=plan_rows[start:start+500]).consume()
    for start in range(0, len(leg_rows), 500):
        session.run("""
            UNWIND $rows AS r MATCH (p:RoutePlan {id:r.plan_id}) MATCH (s:ServiceLeg {id:r.service_id})
            MERGE (n:PlannedLeg {id:r.record.id}) SET n += r.record
            MERGE (p)-[:HAS_LEG]->(n) MERGE (n)-[:USES_SERVICE]->(s)
        """, rows=leg_rows[start:start+500]).consume()


def import_benchmark(driver, database: str, inputs: dict) -> dict:
    """Import only into an empty target or a graph that already passes full parity."""
    with driver.session(database=database) as session:
        before = session.run("MATCH (n) RETURN count(n) AS n").single()["n"]
    if before:
        preflight = audit(driver, database, inputs)
        if preflight["result"] != "PASS":
            raise RuntimeError("Refusing import into a non-empty graph that fails canonical parity")
    with driver.session(database=database) as session:
        _import_rows(session, inputs)
        enrichment = enrich_ports(session, inputs["datasets"]["ports.json"])
    if enrichment["missing"] or enrichment["conflicting"]:
        raise RuntimeError("Port metadata enrichment is incomplete.")
    report = audit(driver, database, inputs)
    report["port_entity_enrichment"] = {key: len(value) for key, value in enrichment.items()}
    report["import_action"] = "MERGE_REPLAY" if before else "INITIAL_IMPORT"
    if report["result"] != "PASS":
        raise RuntimeError(f"Benchmark import completed with {report['mismatch_count']} parity mismatches")
    return report


def connection_settings(uri: str) -> tuple[str, str, str]:
    _guard_target(uri, os.getenv("NEO4J_DATABASE", DEFAULT_DATABASE))
    password = os.getenv("NEO4J_BENCHMARK_PASSWORD")
    if not password:
        raise ValueError("Set NEO4J_BENCHMARK_PASSWORD in the environment")
    return uri, os.getenv("NEO4J_USERNAME", "neo4j"), password


def write_report(path: Path, report: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
