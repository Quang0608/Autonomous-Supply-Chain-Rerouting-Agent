"""Author F3 cases from fixed labels and canonical source rows, without resolver output."""
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data/builds/research_1500"

PORT_GROUPS = {
    "development": [
        ("SGSIN", "Singaopre"), ("NLRTM", "Roterdam"), ("BRSSZ", "Santtos"),
        ("AUMEL", "Melbourn"), ("VNSGN", "Ho Chi Mihn City"), ("FRLEH", "Le Harve"),
    ],
    "held_out": [
        ("ZADUR", "Durbna"), ("NOOSL", "Oslso"), ("DEHAM", "Hamnurg"),
        ("JPYOK", "Yokohmaa"), ("ARBUE", "Buenos Aiers"), ("BEANR", "Antwepren"),
    ],
}
DUPLICATES = {
    "development": [("La Paz", "ARLPM", "MXLAP"), ("Cleveland", "AUCVN", "CACVA")],
    "held_out": [("Santa Ana", "ARSAN", "MXSN2"), ("Augusta", "AUAGS", "ITAUG")],
}
SERVICE_ROUTES = {
    "development": [("AEQWE", "SGSIN"), ("AUMEL", "SGSIN")],
    "held_out": [("BEANR", "NLRTM"), ("BRSSZ", "ZADUR")],
}


def build():
    ports = {r["port_id"]: r for r in json.loads((DATA / "ports.json").read_text(encoding="utf8"))}
    metadata = {r["port_id"]: r for r in json.loads(
        (ROOT / "data/reference/port_entity_metadata_v1.json").read_text(encoding="utf8"))["ports"]}
    routes = defaultdict(list)
    for service in json.loads((DATA / "services.json").read_text(encoding="utf8")):
        routes[service["origin_port_id"], service["destination_port_id"]].append(service["service_id"])
    cases = []
    for split, groups in PORT_GROUPS.items():
        def add(group, mention, outcome, ids, explanation, kind="port", **context):
            cases.append({"case_id": f"EL{len(cases)+1:03d}", "split": split,
                          "group": group, "kind": kind, "input": {"mention": mention, **context},
                          "outcome": outcome, "expected_ids": sorted(ids), "explanation": explanation})

        for key, typo in groups:
            port = ports[key]
            name = port["name"]
            add(key, f"  {key.lower()}  ", "RESOLVED", [key], "Frozen canonical identifier.")
            add(key, name, "RESOLVED", [key], "Primary name in the operational port table.")
            alias = "Port " + name if "port" not in name.lower().split() else name
            if key == "AUMEL":
                assert ports["AUPOR"]["name"] == alias
                add(key, alias, "AMBIGUOUS", [key, "AUPOR"],
                    "Port Melbourne is a separate canonical name as well as a rendering of Melbourne.")
            else:
                add(key, alias, "RESOLVED", [key], "Port label prefixes the canonical name.")
            add(key, f" PORT  OF  {name.upper()} ", "RESOLVED", [key],
                "Grammatical port name variant with formatting changes.")
            add(key, typo, "AMBIGUOUS", [key], "Misspelling warrants candidate confirmation.",
                country=port["country_code"])
            add(key, name, "RESOLVED", [key], "M49 regional context agrees with the port.",
                region=metadata[key]["region"])
            add(key, name, "AMBIGUOUS", [key], "Country contradicts the exact primary name.",
                country="JP" if port["country_code"] != "JP" else "NL")
        for name, first, second in DUPLICATES[split]:
            assert {key for key, row in ports.items() if row["name"] == name} == {first, second}
            add(name, name, "AMBIGUOUS", [first, second], "Two operational ports share the exact name.")
            add(name, name, "RESOLVED", [second], "Only one homonym is in the stated country.",
                country=ports[second]["country_code"])
        for origin, destination in SERVICE_ROUTES[split]:
            ids = routes[origin, destination]
            assert len(ids) == 1
            add(origin + destination, f"service {ids[0].upper()}", "RESOLVED", ids,
                "Canonical service ID with a grammatical prefix.", kind="service")
            add(origin + destination, f"Service from {ports[origin]['name']} to {ports[destination]['name']}",
                "RESOLVED", ids, "Exactly one operational service has these ordered endpoints.", kind="service")
        terminal = "Pasir Panjang Terminal" if split == "development" else "Maasvlakte terminal"
        add(terminal, terminal, "NOT_FOUND", [], "Terminal cannot be bound to its containing port.",
            location_type="TERMINAL")
        unknown = "Atlantis" if split == "development" else "Xqzzv by the Sea"
        add(unknown, unknown, "NOT_FOUND", [], "No corresponding operational port exists.")
        add(unknown, f"Service from {unknown} to Rotterdam", "NOT_FOUND", [],
            "Unknown origin prevents grounding the service.", kind="service")
        add(unknown, f"SVC-{split}-unknown", "NOT_FOUND", [], "Nonexistent service ID.", kind="service")
    return cases


if __name__ == "__main__":
    path = Path(__file__).with_name("cases.jsonl")
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in build()), encoding="utf8")
