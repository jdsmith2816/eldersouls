"""Audit installed automatic doors against installed packs and native cache admission.

Run with an automatic-doors.json inventory and --out <report.json>. This checks
static eligibility, not quest reachability or the timing of worker attach events.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from scan.config import GAME, MODS, OVERWRITE, ROOT, source_path
from scan.inventory import attached_vmad, release, resolver, u32, walk
from esp_edit import Record


def installed_packs(enabled):
    providers = {}
    for root in [GAME / "Data", *(MODS / mod for mod in reversed(enabled)), OVERWRITE]:
        for path in (root / "SKSE/Plugins/ElderSoulsDeath").glob("*.json"):
            providers[path.name.casefold()] = path
    return providers


def audit(inventory):
    plugins, enabled, _ = release()
    canonical = {plugin["name"].casefold(): plugin["name"] for plugin in plugins}
    packs = []
    for name, path in sorted(installed_packs(enabled).items()):
        pack = json.loads(path.read_text(encoding="utf-8-sig"))
        if all(required.casefold() in canonical for required in pack["requires"]):
            packs.append({"path": source_path(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "data": pack})
    domains = [domain for pack in packs for domain in pack["data"]["domains"]]
    gates = {gate["trigger"]: gate for pack in packs for gate in pack["data"]["gates"]}
    wanted = {row["reference"] for row in inventory["automatic"]}
    wanted.update(row["base"] for row in inventory["automatic"])
    wanted.update(entry["destination"] for row in inventory["automatic"] for entry in row["entries"])
    wanted.update(gates)
    for gate in gates.values():
        wanted.add(gate["destination"])
        if gate.get("quest"):
            wanted.add(gate["quest"])
    for domain in domains:
        wanted.update(form for field in ("worlds", "cells", "locations") for form in domain[field])
    records = {}
    for plugin in plugins:
        resolve = resolver(plugin, canonical)
        for tag, raw, cell, world in walk((ROOT / plugin["path"]).read_bytes()):
            identity = resolve(u32(raw[12:16]))
            if identity not in wanted and tag not in (b"CELL", b"LCTN"):
                continue
            record = Record(raw)
            row = {"id": identity, "type": record.type, "winner": plugin["name"],
                   "sha256": hashlib.sha256(raw).hexdigest(), "flags": record.flags,
                   "edid": record.text(b"EDID"), "cell": resolve(cell), "world": resolve(world)}
            for field in (b"NAME", b"XTEL", b"XLCN", b"PNAM", b"XESP"):
                row[field.decode()] = resolve(u32(record.get(field)))
            if tag == b"DOOR":
                row["fnam"] = u32((record.get(b"FNAM") or b"").ljust(4, b"\0"))
            if record.get(b"VMAD"):
                row["scripts"] = attached_vmad(record.get(b"VMAD"), resolve, quest=tag == b"QUST")
            if tag == b"REFR" and record.get(b"DATA"):
                row["position"] = list(struct.unpack("<6f", record.get(b"DATA")[:24]))
            records[identity] = row

    def domain_matches(reference):
        place = records[reference]
        cell = records.get(place["cell"], {})
        forms = {place["cell"], place["world"] or cell.get("world")}
        for location in (place["XLCN"], cell.get("XLCN")):
            for _ in range(32):
                if not location:
                    break
                forms.add(location)
                location = records[location]["PNAM"]
        return [domain for domain in domains if any(form in forms for field in ("cells", "worlds", "locations") for form in domain[field])]

    rows = []
    for candidate in inventory["automatic"]:
        identity = candidate["reference"]
        door = records[identity]
        base = records[door["NAME"]]
        destination = door["XTEL"]
        matches = domain_matches(destination) if destination else []
        gate = gates.get(identity, gates.get(door["NAME"]))
        if gate:
            assert gate["destination"] in records
            assert not gate.get("quest") or gate["quest"] in records
        intercept = bool(gate and gate["intercept"])
        covered = base["type"] == "DOOR" and bool(destination) and (intercept or bool(matches))
        guarded = any(domain["classification"] != "Returnable" for domain in matches) or intercept
        rows.append({"door": identity, "plugin": identity.rsplit(":", 1)[0], "winner": door["winner"],
                     "destination": destination, "destination_cell": records[destination]["cell"] if destination else None,
                     "domains": [{key: domain[key] for key in ("key", "index", "classification", "windows")} for domain in matches],
                     "guarded": guarded, "covered": covered, "gate": gate, "base": door["NAME"],
                     "fnam": base.get("fnam"), "initially_disabled": bool(door["flags"] & 0x800),
                     "scripts": [script["name"] for script in door.get("scripts", [])],
                     "source": door, "landing": records.get(destination)})
    return {"scope": "Static installed-record and pack eligibility. Guarded means potentially blocked, not blocked at every quest stage. Covered means TrackAutomaticDoor admits an attached door, not a runtime timing guarantee.",
            "plugins": plugins, "packs": [{key: pack[key] for key in ("path", "sha256")} for pack in packs],
            "native_sha256": hashlib.sha256((ROOT / "plugins/elder-souls-death/src/EntryWarnings.cpp").read_bytes()).hexdigest(),
            "rows": rows, "uncovered_guarded": [row["door"] for row in rows if row["guarded"] and not row["covered"]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    result = audit(json.loads(args.inventory.read_text(encoding="utf-8")))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("| Door FormID | Plugin | Destination | Guarded | Covered |")
    print("| --- | --- | --- | --- | --- |")
    for row in result["rows"]:
        print(f'| {row["door"].rsplit(":", 1)[1]} | {row["plugin"]} | {row["destination"]} | {"yes" if row["guarded"] else "no"} | {"yes" if row["covered"] else "no"} |')
    print("Uncovered guarded doors:", result["uncovered_guarded"])


if __name__ == "__main__":
    main()
