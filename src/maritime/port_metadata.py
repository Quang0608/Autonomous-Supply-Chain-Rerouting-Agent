"""Versioned port metadata and in-place Neo4j enrichment."""
import json
from functools import lru_cache
from pathlib import Path

METADATA = Path(__file__).resolve().parents[2] / "data/reference/port_entity_metadata_v1.json"
VERSION = "port-entity-metadata/1"
LINK_PROPERTIES = ("link_metadata", "link_name", "link_aliases", "link_country_code", "link_region")


@lru_cache(maxsize=1)
def metadata_by_id():
    document = json.loads(METADATA.read_text(encoding="utf-8"))
    rows = {row["port_id"]: row for row in document["ports"]}
    if document["version"] != VERSION or len(rows) != len(document["ports"]):
        raise ValueError("Invalid port entity metadata version or duplicate ID.")
    return rows


def matching_metadata(ports):
    metadata = metadata_by_id()
    return [metadata[row["port_id"]] for row in ports if row["port_id"] in metadata
            and all(row.get(field) == metadata[row["port_id"]].get(field)
                    for field in ("name", "country_code", "country", "latitude", "longitude"))]


def graph_properties(row):
    return dict(zip(LINK_PROPERTIES, (
        json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        row["name"], row["aliases"], row["country_code"], row["region"],
    )))


def enrich_ports(session, ports):
    """Update only metadata properties on existing canonically matching Port nodes."""
    expected = {row["port_id"]: row for row in ports}
    metadata = {row["port_id"]: row for row in matching_metadata(ports)}

    def apply(tx):
        existing = {}
        for record in tx.run("MATCH (p:Port) RETURN p.id AS id, properties(p) AS props"):
            existing.setdefault(record["id"], []).append(record["props"])
        report = {"updated": [], "unchanged": [], "missing": [], "conflicting": []}
        updates = []
        for key, port in sorted(expected.items()):
            nodes = existing.get(key, [])
            if not nodes:
                report["missing"].append(key)
                continue
            if len(nodes) != 1 or key not in metadata:
                report["conflicting"].append(key)
                continue
            node = nodes[0]
            canonical = json.loads(node.get("canonical_json") or "null")
            if canonical != port:
                report["conflicting"].append(key)
                continue
            props = graph_properties(metadata[key])
            if all(node.get(field) == value for field, value in props.items()):
                report["unchanged"].append(key)
                continue
            updates.append({"id": key, "props": props})
            report["updated"].append(key)
        # Fail closed on incomplete or inconsistent graphs.
        if report["missing"] or report["conflicting"]:
            report["updated"] = []
            return report
        if updates:
            tx.run("UNWIND $rows AS row MATCH (p:Port {id: row.id}) SET p += row.props",
                   rows=updates).consume()
        return report

    report = session.execute_write(apply)
    if not report["missing"] and not report["conflicting"]:
        for prop in ("link_name", "link_country_code", "link_region"):
            session.run(f"CREATE INDEX port_{prop} IF NOT EXISTS FOR (p:Port) ON (p.{prop})").consume()
        session.run("CREATE FULLTEXT INDEX port_link_names IF NOT EXISTS "
                    "FOR (p:Port) ON EACH [p.link_name, p.link_aliases]").consume()
    return report
