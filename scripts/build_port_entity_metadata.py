"""Build the F3 metadata snapshot from frozen ports and a saved UN M49 overview HTML."""
import argparse
import hashlib
import html
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
M49_URL = "https://unstats.un.org/unsd/methodology/m49/overview/"


def build(ports_path, m49_path, output):
    m49_bytes = m49_path.read_bytes()
    regions = {}
    for record in re.findall(r"<tr[^>]*>(.*?)</tr>", m49_bytes.decode("utf-8"), re.S):
        cells = [html.unescape(re.sub(r"<[^>]*>", "", text)).strip()
                 for text in re.findall(r"<td[^>]*>(.*?)</td>", record, re.S)]
        if len(cells) >= 12 and cells[0] == "001" and re.fullmatch(r"[A-Z]{2}", cells[10]):
            regions.setdefault(cells[10], list(filter(None, (cells[7], cells[5], cells[3]))))
    if len(regions) < 200:
        raise ValueError("Incomplete M49 country table.")
    ports_bytes = ports_path.read_bytes()
    rows = []
    for port in sorted(json.loads(ports_bytes), key=lambda row: row["port_id"]):
        row = {key: port.get(key) for key in (
            "port_id", "name", "country", "country_code", "latitude", "longitude"
        )}
        name = row["name"]
        # These are renderings of the exact canonical name, without substituting
        # historical cities, terminal names, nearby ports or port operators.
        row["aliases"] = ([f"Port of {name}", f"Port {name}", f"{name} Port"]
                          if name and "port" not in name.casefold().split() else [])
        if row["port_id"] == "BEANR" and name == "Antwerpen":
            row["aliases"].extend(["Antwerp", "Port of Antwerp"])
            row["alternative_name_source"] = "https://www.portofantwerpbruges.com/en/contact/our-locations"
        geography = regions.get(row["country_code"], [])
        row["region"] = geography[0] if geography else None
        row["broader_regions"] = geography[1:]
        row["provenance"] = port.get("source_reference")
        rows.append(row)
    header = {"version": "port-entity-metadata/1", "port_source": "Frozen research_1500 ports.json",
              "ports_sha256": hashlib.sha256(ports_bytes).hexdigest(), "region_source": M49_URL,
              "region_source_sha256": hashlib.sha256(m49_bytes).hexdigest(),
              "alias_provenance": "Grammatical renderings of the source primary name"}
    with output.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(header, ensure_ascii=False)[:-1] + ',\n"ports": [\n')
        handle.write(",\n".join(json.dumps(row, ensure_ascii=False) for row in rows))
        handle.write("\n]}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("m49_html", type=Path)
    args = parser.parse_args()
    build(ROOT / "data/builds/research_1500/ports.json", args.m49_html,
          ROOT / "data/reference/port_entity_metadata_v1.json")
