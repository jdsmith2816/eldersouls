"""Rebase Classic's Serana Dialogue Add-On integration from SDA 2.4.3 onto 4.4.1.

Reads the installed originals of the Classic lane (never writes to it), the SDA 4.4.1 archive and the
SDA Wintersun Patch 4.0 archive from MO2/downloads, and writes:
  <out>/Elder Souls - General Patch.esp   the input General Patch with only the Serana-owned records rebuilt
  <out>/Scripts/*.pex                      the pinned drain05, outfit-call and missing-fragment repairs
  <out>/report.json                         per-record merge decisions and the static verification

usage: python tools/fix/serana/serana_rebase.py [--lane DIR] [--general-patch ESP] [--out DIR]
--general-patch defaults to the lane's General Patch; pass another agent's output to chain repairs.
Rerunning on this script's own output changes nothing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "reconstruct"))
sys.path.insert(0, str(HERE.parent))
from esp_raw import diff as raw_diff, restore
from esp_records import read_plugin
from injection_inventory import inventory
from paths import ROOT
from pex import read_pex
from wjlib import BsaReader
from script_fixes import build_scripts, checked

TOOL = HERE / "SeranaRebase"
GP = "Elder Souls - General Patch.esp"
SDA = "SeranaDialogAddon.esp"
SDE = "Serana Dialogue Edit.esp"
WSDA = "Wintersun - Faiths of Skyrim - SeranaDialogAddon Patch.esp"
SDA_ARCHIVE = ("Serana Dialogue Add-On SE 32161 4.4.1 2026-10-06T03-03Z qTl1Sxbqw.7z",
               "03b96b2c9bfc16f506eb17dce7e7fe0a595b7e16782a091d8407a5cf85806bf0")
WSDA_ARCHIVE = ("SDA Wintersun Patch-32161-4-0WintersunPatch-1635256824.7z",
                "88f6d0037d8a246ce2a2d64361984c158512d8679d70df6d512e44be6af40be4")
# Installed 1.5.3 originals this repair reads. The General Patch input is not pinned: other repairs may precede this one.
ORIGINALS = {
    "mods/Serana Dialogue Add-On/SeranaDialogAddon.esp": "5d64f870eca13e540be9",
    "mods/Serana Dialogue Edit/Serana Dialogue Edit.esp": "f3db33f15981a7b4d11e",
    "mods/Wintersun - Serana Dialogue Add-On Patch/Wintersun - Faiths of Skyrim - SeranaDialogAddon Patch.esp": "a5fb1e90510e71821fd0",
    "mods/Wintersun - Faiths of Skyrim/Wintersun - Faiths of Skyrim.esp": "7c2f4f45f75db30c32ab",
}
DA10 = "022F08:Skyrim.esm"
VANILLA = ["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"]
MERGED_TYPES = {"INFO", "DIAL", "QUST", "REFR"}
REPLACED_MOD = "Serana Dialogue Add-On"
PRIMITIVE = {"int", "float", "bool", "string", "int[]", "float[]", "bool[]", "string[]"}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def key_str(owner: str, fid: int, names: dict) -> str:
    return f"{fid:06X}:{names.get(owner.casefold(), owner)}"


def extract(archive: Path, members: list[str], dest: Path) -> None:
    if all((dest / m).exists() for m in members):
        return
    dest.mkdir(parents=True, exist_ok=True)
    subprocess.run(["7z", "x", "-y", f"-o{dest}", str(archive), *members], check=True, stdout=subprocess.DEVNULL)


def records_of(path: Path, own_name: str) -> dict:
    masters, recs = read_plugin(path)
    out = {}
    for tag, fid, edid in recs:
        owner = masters[fid >> 24] if fid >> 24 < len(masters) else own_name
        out[(owner.casefold(), fid & 0xFFFFFF)] = (tag, edid)
    return out


class Scripts:
    """Winning compiled script per name: loose files by mod priority, then plugin BSAs by load order."""

    def __init__(self, lane: Path, profile: str, load_order: list[str], providers: dict, sda_bsa: Path):
        lines = (lane / "profiles" / profile / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()
        self.loose = {}
        for line in lines:
            if not line.startswith("+") or line[1:] == REPLACED_MOD:
                continue
            folder = lane / "mods" / line[1:]
            for sub in ("scripts", "Scripts"):
                d = folder / sub
                if d.is_dir():
                    for f in d.glob("*.pex"):
                        self.loose.setdefault(f.stem.lower(), f)
        self.bsa = {}
        data = lane / "Stock Game" / "Data"
        archives = [data / n for n in ("Skyrim - Misc.bsa", "Update.bsa", "Dawnguard.bsa", "HearthFires.bsa", "Dragonborn.bsa")]
        for name in load_order:
            if name.casefold() == SDA.casefold():
                archives.append(sda_bsa)
                continue
            plugin = providers.get(name.casefold())
            if plugin:
                stem = Path(name).stem
                folder = Path(plugin).parent
                archives.extend(p for p in [folder / f"{stem}.bsa", *sorted(folder.glob(f"{stem} - *.bsa"))] if p.exists())
        for archive in archives:
            if not archive.exists():
                continue
            reader = BsaReader(archive)
            for member in reader.files:
                if member.startswith("scripts\\") and member.endswith(".pex"):
                    self.bsa[member[8:-4]] = (archive, member)
            reader.close()

    def declared(self, name: str):
        name = name.lower()
        if name in self.loose:
            source, data = str(self.loose[name]), self.loose[name].read_bytes()
        elif name in self.bsa:
            archive, member = self.bsa[name]
            reader = BsaReader(archive)
            data = reader.read(member)
            reader.close()
            source = f"{archive.name}:{member}"
        else:
            return None, None
        return source, read_pex(data).get(name)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lane", type=Path, default=ROOT / "MO2")
    parser.add_argument("--profile", default="1. Elder Souls")
    parser.add_argument("--general-patch", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch" / "groupb" / "serana" / "out")
    parser.add_argument("--state", type=Path, default=ROOT / ".scratch" / "groupb" / "serana" / "state")
    args = parser.parse_args()
    lane, out, state = args.lane.resolve(), args.out.resolve(), args.state.resolve()
    for rel, prefix in ORIGINALS.items():
        if not sha(lane / rel).startswith(prefix):
            raise ValueError(f"Installed original changed: {rel}")
    downloads = ROOT / "MO2" / "downloads"
    for name, digest in (SDA_ARCHIVE, WSDA_ARCHIVE):
        if sha(downloads / name) != digest:
            raise ValueError(f"Unexpected archive: {name}")
    archive = downloads / SDA_ARCHIVE[0]
    sda_dir = state / "sda441"
    extract(archive, [SDA, "SeranaDialogAddon.bsa"], sda_dir)
    sda441 = sda_dir / SDA
    wsda_dir = state / "wsda40"
    extract(downloads / WSDA_ARCHIVE[0], ["SDA Wintersun Patch.esp", "Scripts/wsn_trackerquest_quest.pex"], wsda_dir)

    strings = state / "strings"
    if not strings.is_dir():
        reader = BsaReader(lane / "Stock Game" / "Data" / "Skyrim - Interface.bsa")
        strings.mkdir(parents=True)
        for member in reader.files:
            if member.startswith("strings\\") and "_english." in member:
                (strings / member[8:]).write_bytes(reader.read(member))
        reader.close()
    data = inventory(lane, args.profile)
    providers = {p["name"].casefold(): p["path"] for p in data["plugins"]}
    names = {p["name"].casefold(): p["name"] for p in data["plugins"]}
    load_order = list(VANILLA)
    load_order += [line[1:] for line in (lane / "profiles" / args.profile / "plugins.txt").read_text(encoding="utf-8-sig").splitlines() if line.startswith("*")]
    gp_input = (args.general_patch or Path(providers[GP.casefold()])).resolve()
    if gp_input.name.casefold() != GP.casefold():
        raise ValueError(f"--general-patch must be named {GP}; FormIDs of its own records depend on the name")
    pins = json.loads((HERE / "inputs.json").read_text())
    checked(sda441.read_bytes(), pins["plugin_sha256"], SDA)
    by_name = {p["name"].casefold(): p for p in data["plugins"]}
    keys = {n: {(r["owner"].casefold(), r["id"]): (r["type"], r["editorId"]) for r in by_name[n.casefold()]["records"]} for n in load_order}
    keys[GP] = records_of(gp_input, GP)
    new = records_of(sda441, SDA)
    old = keys[SDA]
    slot = load_order.index(SDA)
    gp_slot = load_order.index(GP)

    def path_of(name):
        return str(gp_input) if name.casefold() == GP.casefold() else providers[name.casefold()]

    def sda_base(k):
        # SDA's own change is measured against what its author built on: 2.4.3 where it had the record,
        # else the vanilla masters (its only masters), never against unrelated plugins loading before it.
        if k in old:
            return providers[SDA.casefold()]
        before = [n for n in VANILLA if k in keys[n]]
        return path_of(before[-1]) if before else None

    plan_records, after_gp = [], []
    for k, (tag, edid) in sorted(new.items()):
        if k[0] == SDA.casefold() or tag not in MERGED_TYPES:
            continue
        later = [n for n in load_order[slot + 1:] if k in keys[n]]
        if not later or later[-1] not in (GP, SDE):
            if any(n in (GP, SDE) for n in later):
                after_gp.append(f"{key_str(*k, names)} {tag} won by {later[-1]}")
            continue
        plan_records.append({"key": key_str(*k, names), "type": tag, "winner": path_of(later[-1]),
                             "winnerIsGp": later[-1] == GP, "base": sda_base(k)})
    if after_gp:
        raise ValueError("Serana records won by a plugin after the General Patch: " + "; ".join(after_gp))
    topics = {}
    dial_keys = {k for n in (SDE, GP) for k, v in keys[n].items() if v[0] == "DIAL"} | {k for k, v in new.items() if v[0] == "DIAL" and k[0] != SDA.casefold()}
    for k in dial_keys:
        chain = [n for n in load_order[:gp_slot] if k in (new if n == SDA else keys[n])]
        if chain:
            winner = str(sda441) if chain[-1] == SDA else path_of(chain[-1])
            topics[key_str(*k, names)] = {"winner": winner}

    scripts = Scripts(lane, args.profile, load_order, providers, sda_dir / "SeranaDialogAddon.bsa")
    source, da10_script = scripts.declared("QF_DA10_00022F08")
    if da10_script is None:
        raise ValueError("No winning QF_DA10_00022F08 script")
    out.mkdir(parents=True, exist_ok=True)
    state.mkdir(parents=True, exist_ok=True)
    plan = {
        "generalPatch": {"input": str(gp_input), "output": str(out / GP)},
        "sda441": str(sda441),
        "sde": path_of(SDE),
        "stringsFolder": str(strings),
        "records": plan_records,
        "topics": topics,
        "da10": {"key": DA10, "script": "QF_DA10_00022F08", "declared": sorted(da10_script["properties"]), "base": path_of("Skyrim.esm")},
        "loadOrder": load_order,
    }
    plan_file = state / "plan.json"
    plan_file.write_text(json.dumps(plan, indent=1), encoding="utf-8")
    raw_report = state / "merge.json"
    subprocess.run(["dotnet", "run", "-c", "Release", "--project", str(TOOL), "--", "rebase", str(plan_file), str(raw_report)], check=True)
    merge = json.loads(raw_report.read_text(encoding="utf-8"))

    def parse(k):
        fid, owner = k.split(":", 1)
        return owner.casefold(), int(fid, 16)
    keep = {parse(r["key"]) for r in merge["records"] if r["action"] != "unchanged"} | {parse(k) for k in merge["parentTopics"]}
    restored = restore(str(gp_input), str(out / GP), keep)
    byte_diff = raw_diff(str(gp_input), str(out / GP))
    script_fixes = build_scripts({"SeranaDialogAddon.bsa": sda_dir / "SeranaDialogAddon.bsa",
                                  "Skyrim - Misc.bsa": lane / "Stock Game/Data/Skyrim - Misc.bsa"},
                                 state / "scripts", out)

    # Static verification of every record this repair wrote.
    lo_new = {n: (new if n == SDA else keys[n]) for n in load_order}
    lo_new[GP] = records_of(out / GP, GP)
    out_masters, _ = read_plugin(out / GP)
    problems = []
    for m in out_masters:
        if m not in load_order[:gp_slot]:
            problems.append(f"master {m} does not load before {GP}")
    for row in byte_diff["changed"]:
        if parse(row["record"].split()[0]) not in keep:
            problems.append(f"unowned record changed: {row['record']}")
    for row in byte_diff["added"]:
        if parse(row.split()[0]) not in keep:
            problems.append(f"unowned record added: {row}")
    for k in merge["parentTopics"]:
        later = [n for n in load_order[gp_slot + 1:] if parse(k) in keys[n]]
        if later:
            problems.append(f"topic {k} added to {GP} is overridden later by {later}")
    if byte_diff["removed"]:
        problems.append(f"records removed: {byte_diff['removed']}")
    known = set()
    for n in load_order[:gp_slot + 1]:
        known.update(lo_new[n].keys())
    scripts_checked = []
    for rec in merge["records"]:
        if rec["action"] == "unchanged":
            continue
        for link in rec["links"]:
            if ":" not in link:
                continue
            fid, owner = link.split(":", 1)
            if owner == "Skyrim.esm" and int(fid, 16) < 0x800:
                continue  # engine-reserved forms such as PlayerRef (000014) exist without a record
            if (owner.casefold(), int(fid, 16)) not in known:
                problems.append(f"{rec['key']}: unresolved link {link}")
        for s in rec["scripts"]:
            if "properties" not in s:
                if s.get("fragments"):
                    src, decl = scripts.declared(s["name"])
                    if decl is None:
                        problems.append(f"{rec['key']}: fragment script {s['name']} not found")
                    else:
                        missing = [f for f in s["fragments"] if f.lower() not in decl["functions"]]
                        if missing:
                            problems.append(f"{rec['key']}: {s['name']} lacks fragment functions {missing}")
                    scripts_checked.append({"record": rec["key"], "script": s["name"], "source": src, "fragments": s["fragments"]})
                continue
            src, decl = scripts.declared(s["name"])
            if decl is None:
                problems.append(f"{rec['key']}: script {s['name']} not found")
                continue
            filled = {p["Name"].lower() for p in s["properties"]}
            undeclared = sorted(filled - set(decl["properties"]))
            # Primitive properties left unset keep their script defaults; object properties left unset are None.
            unfilled = sorted(p for p in set(decl["properties"]) - filled if decl["properties"][p].lower() not in PRIMITIVE)
            base = next((b for b in rec.get("baseScripts", []) if b.get("properties") is not None and b["name"].lower() == s["name"].lower() and b["owner"] == s["owner"]), None)
            preexisting = sorted(set(unfilled) - {p["Name"].lower() for p in base["properties"]}) if base else []
            if undeclared:
                problems.append(f"{rec['key']}: {s['name']} fills undeclared {undeclared}")
            if set(unfilled) - set(preexisting):
                problems.append(f"{rec['key']}: {s['name']} leaves {sorted(set(unfilled) - set(preexisting))} unset")
            for p in s["properties"]:
                if p["kind"].startswith("ScriptObjectProperty") and p["value"].startswith("000000:Null"):
                    problems.append(f"{rec['key']}: {s['name']}.{p['Name']} is None")
            scripts_checked.append({"record": rec["key"], "owner": s["owner"], "script": s["name"], "source": src,
                                    "filled": len(filled), "declared": len(decl["properties"]), "unsetObjectProperties": unfilled,
                                    "unsetInVanillaToo": preexisting})
    report = {"generalPatch": {"input": str(gp_input), "output": str(out / GP), "sha256": sha(out / GP)},
              "da10ScriptSource": source, "merge": merge, "restoredUnownedRecords": len(restored),
              "scriptFixes": script_fixes,
              "byteDiff": {k: byte_diff[k] for k in ("added", "changed", "removed", "sameBytes")}, "scripts": scripts_checked, "problems": problems,
              "sdaScriptDependencies": dependencies(scripts, sda_dir / "SeranaDialogAddon.bsa"),
              "wintersunPatch": wintersun_check(wsda_dir, lane, sda441, state)}
    if report["sdaScriptDependencies"]["missingStaticFunctions"]:
        problems.append("SDA 4.4.1 calls static functions its providers lack")
    if not report["wintersunPatch"]["matches"]:
        problems.append("SDA Wintersun Patch 4.0 is not the installed 3.0 patch minus DA10")
    (out / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    changed = [r for r in merge["records"] if r["action"] != "unchanged"]
    conflicts = [c for r in merge["records"] for c in r["conflicts"]]
    print(f"{len(changed)} records rebuilt, {len(conflicts)} conflicts, {len(problems)} verification problems")
    for p in problems:
        print("PROBLEM", p)
    if problems:
        sys.exit(1)


def dependencies(scripts: Scripts, bsa: Path) -> dict:
    """Every script type SDA 4.4.1 names, and every global function it calls, against the scripts the lane provides."""
    reader = BsaReader(bsa)
    own = {m[8:-4] for m in reader.files if m.startswith("scripts\\") and m.endswith(".pex")}
    primitive = {"int", "float", "bool", "string", "none", "var", ""}
    unresolved, missing, cache = {}, {}, {}
    for member in sorted(own):
        for obj in read_pex(reader.read(f"scripts\\{member}.pex")).values():
            for t in obj["types"] - primitive:
                if t not in own and t not in scripts.loose and t not in scripts.bsa:
                    unresolved.setdefault(t, []).append(member)
            for cls, fn in obj["calls"]:
                if cls not in cache:
                    cache[cls] = scripts.declared(cls)[1]
                if cache[cls] is not None and fn not in cache[cls]["functions"]:
                    missing.setdefault(f"{cls}.{fn}", []).append(member)
    reader.close()
    return {"scriptsChecked": len(own), "unresolvedTypes": unresolved, "missingStaticFunctions": missing}


def wintersun_check(wsda_dir: Path, lane: Path, sda441: Path, state: Path) -> dict:
    """The author's 4.0 Wintersun patch must equal the installed 3.0 patch minus its DA10 override, and its SDA forms must exist in 4.4.1."""
    patch40 = wsda_dir / "SDA Wintersun Patch.esp"
    installed = lane / "mods" / "Wintersun - Serana Dialogue Add-On Patch" / WSDA
    dump = state / "wsda-dump"
    subprocess.run(["dotnet", "run", "-c", "Release", "--project", str(TOOL), "--", "dump", str(dump),
                    f"v30={installed}", f"v40={patch40}"], check=True, stdout=subprocess.DEVNULL)
    records = {}
    links = set()
    for d in sorted(dump.iterdir()):
        a, b = d / "v30.txt", d / "v40.txt"
        records[d.name] = "identical" if a.exists() and b.exists() and a.read_text() == b.read_text() else (
            "only in 3.0" if a.exists() and not b.exists() else "differs")
        if b.exists():
            text = b.read_text()
            links.update(line.split()[1] for line in text[text.index("LINKS"):].splitlines()[1:] if "SeranaDialogAddon.esp" in line)
    sda_old = records_of(lane / "mods" / "Serana Dialogue Add-On" / SDA, SDA)
    sda_new = records_of(sda441, SDA)
    forms = {}
    for link in sorted(links):
        k = (SDA.casefold(), int(link.split(":")[0], 16))
        forms[link] = {"old": sda_old.get(k), "new": sda_new.get(k)}
    # The tracker script's properties must all be filled by the quest's VMAD.
    text = (next(dump.glob("*WSN_TrackerQuest_Quest")) / "v40.txt").read_text()
    section = text[text.index("Name => WSN_TrackerQuest_Quest"):]
    filled = {line.split("=>")[1].strip().lower() for line in section.splitlines() if line.startswith(" " * 32 + "Name => ")}
    props = read_pex((wsda_dir / "Scripts" / "wsn_trackerquest_quest.pex").read_bytes())["wsn_trackerquest_quest"]["properties"]
    declared = {p for p, t in props.items() if t.lower() not in PRIMITIVE}
    ok = (all(v == "identical" for n, v in records.items() if "DA10" not in n)
          and records.get("Skyrim_022F08_DA10") == "only in 3.0"
          and all(f["new"] and f["old"] == f["new"] for f in forms.values())
          and declared <= filled)
    return {"records": records, "sdaForms": forms, "trackerScript": {"objectPropertiesDeclared": len(declared), "unset": sorted(declared - filled)}, "matches": ok}


if __name__ == "__main__":
    main()
