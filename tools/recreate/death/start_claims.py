"""Classify where each Alternate Start (LAL and New Beginnings) start puts the death controller's first respawn point.

The controller claims the start position as the first respawn point unless the place is unsafe (UnsafeCells, a
LocTypeJail location) or lies in a location with a generated dungeon keyword. A deferred claim lands on the first
safe, idle spot the player reaches outside. This resolves each start's destination from the winning records and
applies the same tests. The tests mirror Papyrus `Location.HasKeyword`, which reads the location's own keywords.

Each start also names the Statue of Mara's topic infos that choose it. `statue_warnings` turns the classification into
the statue's warning lines: every info of a deferred start gets one, so the warning shows exactly when the claim defers.

The run exits 1 when a start the curator decided on gets another outcome. Read-only; writes start-claims.md and
start-claims.json to --out.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from esp_edit import Record  # noqa: E402
from scan.inventory import walk  # noqa: E402

LAL = "Alternate Start - Live Another Life.esp"
NB = "Alternate Start - Live Another Life - New Beginnings.esp"
RUMORS = f"{LAL}:07A334"
JAIL_KEYWORD = "Skyrim.esm:01CD59"
CLAIM, JAIL, DUNGEON, MQ101 = "claim", "defer-jail", "defer-dungeon", "defer-mq101"
RECORDS = ROOT / ".scratch/death-audit/scan-cache.json"
# Warning texts live in guard_policy.json `statue_warnings`.
WARN_CELL, WARN_HERE, WARN_HELGEN = "cell", "here", "helgen"
# Deferred starts that begin locked in a cell although their location is a dungeon rather than a jail.
IMPRISONED = {"Escape this cell", "Imprisoned by the Thalmor"}


def lal(*ids):
    return [f"{LAL}:{local}" for local in ids]


def nb(*ids):
    return [f"{NB}:{local}" for local in ids]


# (source, label, destination, statue topic infos that choose the start). Destinations: ("alias", RumorsOfWar alias
# index), ("ref", id), ("refs", [ids]), ("cells", [ids]), ("random", controller quest, location keyword) or
# ("deferred", outcome, note) or ("special", note).
STARTS = [
    ("LAL", "Ship: Solitude", ("alias", 10), lal("00C717")), ("LAL", "Ship: Dawnstar", ("alias", 11), lal("00C719")),
    ("LAL", "Ship: Windhelm", ("alias", 12), lal("00C71B")),
    ("LAL", "Ship: Raven Rock", ("special", "RRShipRide.SetSail(Player, 0): Northern Maiden ride to Raven Rock docks"), lal("0C676E")),
    ("LAL", "House: Proudspire Manor", ("alias", 13), lal("00C71D")), ("LAL", "House: Vlindrel Hall", ("alias", 17), lal("00C71F")),
    ("LAL", "House: Breezehome", ("alias", 19), lal("00C723")), ("LAL", "House: Honeyside", ("alias", 20), lal("00C721")),
    ("LAL", "House: Shoal's Rest Farm", ("alias", 22), lal("00C725")), ("LAL", "House: Heljarchen Hall", ("alias", 93), lal("0A815C")),
    ("LAL", "House: Lakeview Manor", ("alias", 92), lal("0A815E")), ("LAL", "House: Windstad Manor", ("alias", 94), lal("0A815F")),
    ("LAL", "Guild: Companions", ("alias", 33), lal("00C729")), ("LAL", "Guild: College of Winterhold", ("alias", 34), lal("00C72B")),
    ("LAL", "Guild: Dark Brotherhood", ("alias", 35), lal("00C72D")), ("LAL", "Guild: Thieves Guild", ("alias", 42), lal("00C72F")),
    ("LAL", "Guild: Dawnguard", ("ref", "Dawnguard.esm:006E62"), lal("052073")),
    ("LAL", "Guild: Lord Harkon's Court", ("special", "no player MoveTo in stage 9; DLC1VQ02 stages place the player at Castle Volkihar"), lal("052075")),
    ("LAL", "Inn: Sleeping Giant (Riverwood)", ("alias", 23), lal("00C741")), ("LAL", "Inn: Braidwood (Kynesgrove)", ("alias", 24), lal("00C73B")),
    ("LAL", "Inn: Four Shields (Dragon Bridge)", ("alias", 25), lal("00C735")), ("LAL", "Inn: Vilemyr (Ivarstead)", ("alias", 26), lal("00C739")),
    ("LAL", "Inn: Frostfruit (Rorikstead)", ("alias", 27), lal("00C743")), ("LAL", "Inn: Dead Man's Drink (Falkreath)", ("alias", 28), lal("00C737")),
    ("LAL", "Inn: Windpeak (Dawnstar)", ("alias", 29), lal("00C733")), ("LAL", "Inn: Frozen Hearth (Winterhold)", ("alias", 30), lal("00C745")),
    ("LAL", "Inn: Moorside (Morthal)", ("alias", 31), lal("00C73D")), ("LAL", "Inn: Nightgate", ("alias", 32), lal("00C73F")),
    ("LAL", "Inn: Retching Netch (Raven Rock)", ("alias", 91), lal("06A9B6")), ("LAL", "Inn: Bee and Barb (Riften)", ("alias", 86), lal("08E13C")),
    ("LAL", "Inn: Silver-Blood (Markarth)", ("alias", 87), lal("08E142")), ("LAL", "Inn: Winking Skeever (Solitude)", ("alias", 88), lal("08E144")),
    ("LAL", "Inn: Bannered Mare (Whiterun)", ("alias", 89), lal("08E146")), ("LAL", "Inn: Candlehearth Hall (Windhelm)", ("alias", 90), lal("08E148")),
    ("LAL", "Inn: Old Hroldan", ("ref", f"{LAL}:0D5A76"), lal("0D0973")),
    ("LAL", "Army: Imperial Legion", ("alias", 48), lal("00C74B")), ("LAL", "Army: Stormcloaks", ("alias", 49), lal("00C74D")),
    ("LAL", "Outlaw in the wilds (bandit lair)", ("random", f"{LAL}:1219B6", "Skyrim.esm:0130DF"), lal("00C747")),
    ("LAL", "Camping in the woods", ("alias", 54), lal("00C74F")), ("LAL", "Shipwrecked", ("alias", 55), lal("00C751")),
    ("LAL", "Vampire in a secluded lair", ("random", f"{LAL}:126AB9", "Skyrim.esm:0130EB"), lal("0143BB")),
    ("LAL", "Necromancer in a secret location", ("alias", 59), lal("015956")), ("LAL", "Vigilant of Stendarr", ("alias", 69), lal("019F81")),
    ("LAL", "Warlock's thrall", ("alias", 74), lal("075D10")),
    ("LAL", "Attacked and left for dead", ("random", f"{LAL}:12BBBC", "L4D"), lal("014E8A")),
    ("LAL", "Escape this cell", ("cells", ["Skyrim.esm:021594"]), lal("07477E")),
    ("LAL", "Orc stronghold", ("alias", 56), lal("00C753")), ("LAL", "Khajiit caravan guard", ("alias", 58), lal("014922")),
    ("LAL", "Forsworn native", ("alias", 68), lal("016990")), ("LAL", "Argonian dock worker", ("alias", 70), lal("021620")),
    ("LAL", "Alik'r (Redguard)", ("alias", 71), lal("030894")), ("LAL", "Morrowind refugee (Windhelm)", ("alias", 72), lal("03ED7B")),
    ("LAL", "Morrowind refugee (Raven Rock)", ("ref", f"{LAL}:09DF54"), lal("0515AC")),
    ("LAL", "Thalmor Embassy agent", ("alias", 73), lal("052B3B")), ("LAL", "Erik the Slayer's friend", ("alias", 27), lal("072C78")),
    ("LAL", "Penitus Oculatus", ("alias", 101), lal("24C542")),
    ("LAL", "Vanilla start (Helgen)", ("deferred", MQ101, "the controller initializes once MQ101 completes, when the player leaves Helgen"), lal("00C70F")),
    ("NB", "Skooma addict", ("ref", f"{NB}:014C08"), nb("075D10")), ("NB", "Beggar: Riften", ("ref", f"{NB}:09D81E"), nb("014C0D")),
    ("NB", "Beggar: Markarth Warrens", ("ref", f"{NB}:0842AB"), nb("0842AF")),
    ("NB", "Entombed vampire", ("refs", [f"{NB}:029014", f"{NB}:029015", f"{NB}:098707", f"{NB}:02E118", f"{NB}:02E119", f"{NB}:02E11A"]),
     nb("03D42C", "04252F", "047633", "047634", "047635", "047636", "042530")),
    ("NB", "Alchemist camping", ("ref", f"{NB}:05183B"), nb("05183E")),
    ("NB", "Temple pilgrim", ("refs", [f"{NB}:056957", f"{NB}:056958", f"{NB}:056959", f"{NB}:05695A", f"{NB}:05695B"]),
     nb("056960", "056962", "056964", "056966", "056968", "05696A")),
    ("NB", "Adventurer in a Dwemer ruin", ("ref", f"{NB}:060B62"), nb("060B65")),
    ("NB", "Werewolf at Frostmoon Crag", ("ref", f"{NB}:065C67"), nb("065C6B")),
    # AFLOLALWitchQuest sends the player to the witch or the warlock marker by the player's sex; the statue offers the
    # witch topic to women and the warlock topic to men.
    ("NB", "Witch in a lair", ("refs", [f"{NB}:06AD6F", f"{NB}:06AD6E"]), nb("06AD72", "06AD75")),
    # SendPlayerToJail picks the hold's prison cell at runtime; these are the holds' prison cells.
    ("NB", "Jail", ("cells", ["Skyrim.esm:01677A", "Skyrim.esm:0EF324", "Skyrim.esm:056E88", "Skyrim.esm:05D010", "Skyrim.esm:0EB440",
                             "Skyrim.esm:016203", "Skyrim.esm:0A8B23", "Skyrim.esm:04A376", "Skyrim.esm:0961FF", "Dragonborn.esm:019AD8"]),
     nb("07F187", "07F189", "07F18B", "07F18E", "07F190", "07F192", "07F194", "07F196", "07F198", "0842B2", "07F19A")),
    ("NB", "Imprisoned by the Thalmor", ("ref", f"{NB}:07F19C"), nb("07F19F")),
    ("NB", "Attacked by a dragon", ("ref", f"{NB}:07F1A1"), nb("07F1A4")),
    ("NB", "Hall of the Vigilant", ("ref", f"{NB}:08E4BB"), nb("08E4C0")), ("NB", "Stendarr's Beacon", ("ref", f"{NB}:08E4BA"), nb("08E4C2")),
    ("NB", "Eldergleam Sanctuary", ("ref", f"{NB}:08E4D0"), nb("08E4DC")), ("NB", "Sacellum of Boethiah", ("ref", f"{NB}:08E4D2"), nb("08E4DA")),
    ("NB", "Shrine of Azura", ("ref", f"{NB}:08E4D4"), nb("08E4D8")), ("NB", "Shrine of Peryite", ("ref", f"{NB}:08E4D6"), nb("08E4DE")),
    ("NB", "Statue to Meridia", ("ref", f"{NB}:0935E1"), nb("0935E6")), ("NB", "Shrine of Mehrunes Dagon", ("ref", f"{NB}:0935E4"), nb("0935E8")),
    ("NB", "Wandering merchant / mercenary", ("refs", [f"{NB}:0A2922", f"{NB}:0A2923", f"{NB}:0A2924", f"{NB}:0A2925", f"{NB}:0D535E"]),
     nb("0A2938", "0A293A", "0A293C", "0A293E", "0A2940", "0DA463", "0A2945", "0A2947", "0A2949", "0A294B", "0A294D", "0D5360")),
    ("NB", "Angi's camp", ("ref", f"{NB}:0B6D4E"), nb("0B6D55")),
]

# The curator's decisions (#228): dungeon and hostile-camp starts get the jail starts' deferred claim; the Thalmor
# Embassy agent keeps its start as the first respawn point.
DECIDED = {
    "Outlaw in the wilds (bandit lair)": DUNGEON, "Vampire in a secluded lair": DUNGEON,
    "Necromancer in a secret location": DUNGEON, "Forsworn native": DUNGEON, "Witch in a lair": DUNGEON,
    "Imprisoned by the Thalmor": DUNGEON, "Thalmor Embassy agent": CLAIM,
    "Vanilla start (Helgen)": MQ101,
}


def claim_outcome(cell, location, records, dungeon_keywords, house_keywords, unsafe_cells):
    """The controller's first-claim result at a place: the jail test first, as IsUnsafePlace runs first."""
    keywords = set(records.get(location, {}).get("KWDA", [])) if location else set()
    if cell in unsafe_cells or JAIL_KEYWORD in keywords:
        return JAIL
    if keywords & dungeon_keywords and not keywords & house_keywords:
        return DUNGEON
    return CLAIM


def place_references(cache, wanted):
    """Winning placement of each wanted reference: the last plugin in load order that defines it."""
    plugins = {p["name"]: p for p in cache["plugins"]}
    canonical = {p["name"].casefold(): p["name"] for p in cache["plugins"]}

    def resolver(name):
        masters = plugins[name]["masters"] + [name]
        return lambda fid: (f"{canonical.get(masters[fid >> 24].casefold(), masters[fid >> 24])}:{fid & 0xFFFFFF:06X}"
                            if fid >> 24 < len(masters) else None)

    placed = {}
    for plugin in cache["plugins"]:
        resolve = resolver(plugin["name"])
        here = {ref for ref in wanted if ref.split(":")[0] in plugin["masters"] + [plugin["name"]]}
        if not here:
            continue
        path = ROOT / plugin["path"]
        if not path.is_file():
            continue
        for tag, raw, cell, world in walk(path.read_bytes()):
            if tag in (b"REFR", b"ACHR") and (ident := resolve(struct.unpack_from("<I", raw, 12)[0])) in here:
                data = Record(raw).get(b"DATA")
                placed[ident] = dict(cell=resolve(cell) if cell else None, world=resolve(world) if world else None,
                                     pos=struct.unpack("<3f", data[:12]) if data else None)
    return placed


def classify(cache, dungeon_keywords, house_keywords, unsafe_cells):
    records = cache["records"]
    aliases = {a["index"]: a.get("ALFR") for a in records[RUMORS].get("aliases", [])}
    targets = {}
    for source, label, (kind, *args), _ in STARTS:
        targets[label] = [aliases[args[0]]] if kind == "alias" else [args[0]] if kind == "ref" else args[0] if kind == "refs" else []
    placed = place_references(cache, {ref for refs in targets.values() for ref in refs})
    grid = {(v["world"], *v["grid"]): v["id"] for v in records.values() if v["type"] == "CELL" and v.get("grid") and v.get("world")}

    def landing(ref):
        spot = placed[ref]
        cell = spot["cell"]
        if spot["world"] and spot["pos"]:
            # An exterior reference, persistent ones included, is in the grid cell under its position.
            cell = grid.get((spot["world"], math.floor(spot["pos"][0] / 4096), math.floor(spot["pos"][1] / 4096)), cell)
        return cell

    def place(ref, cell):
        location = records.get(cell, {}).get("XLCN")
        return dict(ref=ref, cell=cell, cell_edid=records.get(cell, {}).get("edid"), location=location,
                    location_edid=records.get(location, {}).get("edid"),
                    outcome=claim_outcome(cell, location, records, dungeon_keywords, house_keywords, unsafe_cells))

    rows = []
    for source, label, (kind, *args), infos in STARTS:
        row = dict(source=source, label=label, kind=kind, infos=infos)
        if kind in ("alias", "ref", "refs"):
            row["places"] = [place(ref, landing(ref)) for ref in targets[label]]
        elif kind == "cells":
            row["places"] = [place(None, cell) for cell in args[0]]
        elif kind == "random":
            quest, keyword = args
            candidates = [v for v in records.values() if v["type"] == "LCTN"
                          and (keyword in v.get("KWDA", []) or (keyword == "L4D" and "L4D" in (v.get("edid") or "")))]
            row["places"] = [dict(ref=None, cell=None, cell_edid=None, location=c["id"], location_edid=c.get("edid"),
                                  outcome=claim_outcome(None, c["id"], records, dungeon_keywords, house_keywords, unsafe_cells))
                             for c in candidates]
        elif kind == "deferred":
            row["outcomes"] = [args[0]]
            row["note"] = args[1]
        else:
            row["note"] = args[0]
        if "places" in row:
            row["outcomes"] = sorted({p["outcome"] for p in row["places"]})
        rows.append(row)
    return rows


def disagreements(rows):
    outcomes = {row["label"]: row.get("outcomes") for row in rows}
    return [f"{label}: expected {expected}, got {', '.join(outcomes.get(label) or ['nothing'])}"
            for label, expected in DECIDED.items() if outcomes.get(label) != [expected]]


def statue_warnings(rows):
    """One warning per statue topic info of a deferred start, with the warning kind it shows. A start whose places
    split between a claim and a deferral cannot warn exactly, so it is an error."""
    warnings = []
    for row in rows:
        outcomes = set(row.get("outcomes", []))
        if not outcomes - {CLAIM}:
            continue
        if CLAIM in outcomes:
            raise ValueError(f"{row['label']}: some places claim and some defer, so the statue cannot warn exactly")
        kind = WARN_HELGEN if MQ101 in outcomes else WARN_CELL if JAIL in outcomes or row["label"] in IMPRISONED else WARN_HERE
        warnings += [dict(info=info, start=row["label"], kind=kind) for info in row["infos"]]
    return warnings


def stage_rows(records, guard_records):
    """Classify every start with a Death build's generated dungeon keywords (guard-records.json)."""
    cache = json.loads(records.read_text(encoding="utf-8"))
    keywords = json.loads(guard_records.read_text(encoding="utf-8"))["keywords"]
    dungeon = {row["id"] for row in keywords if row["blocked"]}
    houses = {row["id"] for row in keywords if row["edid"] == "LocTypePlayerHouse"}
    unsafe = {row["id"] for row in json.loads((HERE / "guard_policy.json").read_text(encoding="utf-8"))["cells"]}
    return classify(cache, dungeon, houses, unsafe)


def markdown(rows, problems, warned):
    lines = ["# Alternate Start first respawn points (generated by start_claims.py)", "",
             f"`{CLAIM}`: the start position is the first respawn point. `{JAIL}`: unsafe (UnsafeCells or LocTypeJail). "
             f"`{DUNGEON}`: the location has a generated dungeon keyword. A deferred claim lands on the first safe, idle spot outside. "
             f"`{MQ101}`: no respawn point until MQ101 completes after escaping Helgen. "
             f"Statue warning: the line the Statue of Mara adds after the start's own line (`{WARN_CELL}`, `{WARN_HERE}` or `{WARN_HELGEN}`).", "",
             "| Source | Start | Cell | Location | First claim | Statue warning |", "|---|---|---|---|---|---|"]
    for row in rows:
        warning = warned.get(row["label"], "")
        if "note" in row:
            lines.append(f"| {row['source']} | {row['label']} | {row['note']} | | {', '.join(row.get('outcomes', []))} | {warning} |")
        elif row["kind"] == "random":
            counts = {o: sum(p["outcome"] == o for p in row["places"]) for o in row["outcomes"]}
            lines.append(f"| {row['source']} | {row['label']} | random | {len(row['places'])} candidate locations | "
                         f"{', '.join(f'{o} ({n})' for o, n in counts.items())} | {warning} |")
        else:
            for p in row["places"]:
                lines.append(f"| {row['source']} | {row['label']} | {p['cell_edid'] or p['cell']} | {p['location_edid'] or ''} | "
                             f"{p['outcome']} | {warning} |")
    lines += ["", "Curator decisions: " + ("all hold." if not problems else "; ".join(problems))]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--records", type=Path, default=RECORDS)
    parser.add_argument("--stage", type=Path, default=ROOT / ".scratch/death-fix",
                        help="Death build stage whose plugin/guard-records.json lists the generated dungeon keywords")
    parser.add_argument("--out", type=Path, help="Report directory (default: the stage)")
    args = parser.parse_args()
    rows = stage_rows(args.records, args.stage / "plugin/guard-records.json")
    problems = disagreements(rows)
    try:
        warnings = statue_warnings(rows)
    except ValueError as error:
        warnings = []
        problems.append(str(error))
    out = args.out or args.stage
    out.mkdir(parents=True, exist_ok=True)
    (out / "start-claims.json").write_text(json.dumps(dict(rows=rows, disagreements=problems, statue_warnings=warnings), indent=1),
                                           encoding="utf-8")
    (out / "start-claims.md").write_text(markdown(rows, problems, {w["start"]: w["kind"] for w in warnings}), encoding="utf-8")
    for problem in problems:
        print(problem)
    print(f"{len(rows)} starts; {len(problems)} problems; {len(warnings)} statue warnings; see {out / 'start-claims.md'}")
    raise SystemExit(1 if problems else 0)


if __name__ == "__main__":
    main()
