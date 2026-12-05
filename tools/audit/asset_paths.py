"""Find broken asset paths that the monster sweep's creatures reach, offline and read-only.

Every record path and every path stored in a reached NIF is resolved through the release
layout's mounted archives and loose files. A path is flagged when it is absolute (a drive
letter), holds a control byte, has no file extension, or does not resolve. Each finding is
compared with the reconstructed 1.5.3 lane and lists same-named files that do resolve.

Run with --collision to report a NIF whose collision block references a later block, because that order crashes the physics job.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import struct
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.audit import script_conflicts as scripts
from tools.dev import monster_inventory as inv
from tools.fix.monsters import nif
from tools.reconstruct.paths import MAIN

SWEEP = ROOT / ".scratch/monster-sweep"
OUT = ROOT / ".scratch/asset-path-fixes"
ORIGINAL = ROOT / "lanes/original"
SIZED = re.compile(rb"\.(?:dds|tga|nif)", re.I)
DRIVE = re.compile(r"^[a-z]:$")


def sized_strings(data: bytes) -> list[str]:
    """Length-prefixed strings ending in an asset extension, wherever they sit in the file."""
    found = []
    for match in SIZED.finditer(data):
        end = match.end()
        for start in range(end - 5, max(4, end - 300) - 1, -1):
            if struct.unpack_from("<I", data, start - 4)[0] == end - start:
                text = data[start:end]
                if b"\0" not in text:
                    found.append(text.decode("cp1252"))
                break
    return found


def engine_path(path: str) -> str:
    """The game drops everything through the last Data folder, as vanilla Dawnguard's build-folder paths rely on."""
    return path.rsplit("/data/", 1)[1] if "/data/" in path else path


def classify(path: str, exists: bool) -> list[str]:
    kinds = []
    parts = path.split("/")
    if any(DRIVE.match(part) for part in parts) or "/users/" in path:
        kinds.append("absolute")
    if engine_path(path) != path:
        kinds.append("data-prefix")
    if any(ord(c) < 0x20 for c in path):
        kinds.append("control-byte")
    if not PurePosixPath(path).suffix:
        kinds.append("no-extension")
    if not exists:
        kinds.append("unresolved")
    return kinds


class Resolver(inv.Assets):
    """The sweep's resolver, plus every sized path string in each NIF (effect shaders, extra data)."""

    def __init__(self, layout):
        super().__init__(layout)
        self.raw = {}
        self.basenames = defaultdict(list)
        for key in self.winners:
            self.basenames[PurePosixPath(key).name].append(key)

    def nif_refs(self, key: str) -> list[dict]:
        if key in self.raw:
            return self.raw[key]
        refs = []
        data = self.read(key)
        try:
            mesh = nif.parse(data)
        except (ValueError, IndexError, struct.error):
            mesh = None
        if mesh is None:
            refs += [dict(raw=s, block=None, block_type="unparsed file", slot=None) for s in dict.fromkeys(sized_strings(data))]
        else:
            for index, (kind, block) in enumerate(zip(mesh.types, mesh.blocks)):
                if kind == "BSShaderTextureSet":
                    refs += [dict(raw=s, block=index, block_type=kind, slot=slot)
                             for slot, s in enumerate(nif.textures(block)) if s]
                elif kind == "NiSourceTexture":
                    extras = struct.unpack_from("<I", block, 4)[0]
                    name = struct.unpack_from("<i", block, 13 + 4 * extras)[0]
                    if block[12 + 4 * extras] and 0 <= name < len(mesh.strings):
                        refs.append(dict(raw=mesh.strings[name], block=index, block_type=kind, slot=None))
                elif kind != "NiDefaultAVObjectPalette":  # holds object names, not file references
                    refs += [dict(raw=s, block=index, block_type=kind, slot=None) for s in dict.fromkeys(sized_strings(block))]
        for ref in refs:
            try:
                ref["path"] = inv.asset_path(ref["raw"], "meshes" if ref["raw"].lower().endswith(".nif") else "textures")
            except ValueError:
                ref["path"] = "outside-data/" + ref["raw"].replace("\\", "/").casefold()
        self.raw[key] = refs
        return refs

    def expand(self, key):
        result = super().expand(key)
        if result["exists"] and key.endswith(".nif") and "nif_refs" not in result:
            result["nif_refs"] = self.nif_refs(key)
            result["dependencies"] = sorted(set(result["dependencies"]) | {r["path"] for r in result["nif_refs"]})
        return result

    def digest(self, key):
        return hashlib.sha256(self.read(key)).hexdigest() if key in self.winners else None


def load_inventory(path: Path):
    data = json.loads(path.read_text(encoding="utf-8"))
    monsters = [dict(id=m["id"], edid=m["edid"], name=m["name"], roots=m["assets"]) for m in data["monsters"]]
    return monsters, data["fingerprint"]


def scan(inventory: Path, cases: Path, out: Path):
    monsters, fingerprint = load_inventory(inventory)
    covered = {member for case in json.loads(cases.read_text(encoding="utf-8"))["cases"] for member in case["members"]}
    classic_layout = scripts.release(MAIN, "1. Elder Souls")
    original_layout = scripts.release(ORIGINAL, "1. Elder Souls")
    classic, original = Resolver(classic_layout), Resolver(original_layout)
    classic_table, _, _ = inv.records(classic_layout)
    original_table, _, _ = inv.records(original_layout)
    record_refs = defaultdict(list)
    for key, row in classic_table.items():
        for asset in row["assets"]:
            record_refs[asset["path"]].append(dict(record=key, type=row["type"], edid=row["edid"], field=asset["field"],
                                                   plugin=row["provider_plugin"]))
    closures, reach = {}, defaultdict(set)

    def closure(path, trail=()):
        if path in closures:
            return closures[path]
        closures[path] = {path}
        result = {path}
        for dep in classic.expand(path)["dependencies"]:
            if dep not in trail:
                result |= closure(dep, (*trail, path))
        closures[path] = result
        return result

    try:
        for monster in monsters:
            for root in monster["roots"]:
                for path in closure(root):
                    reach[path].add(monster["id"])
        findings = []
        for path in sorted(reach):
            engine = engine_path(path)
            exists = engine in classic.winners
            kinds = classify(path, exists)
            if not kinds:
                continue
            parents = []
            for parent, row in classic.dependencies.items():
                for ref in row.get("nif_refs", []):
                    if ref["path"] == path:
                        before = original.read(parent) if parent in original.winners else b""
                        parents.append(dict(nif=parent, provider=row["provider"], sha256=classic.digest(parent),
                                            block=ref["block"], block_type=ref["block_type"], slot=ref["slot"], raw=ref["raw"],
                                            original_sha256=original.digest(parent),
                                            original_has_string=ref["raw"].encode("cp1252") in before))
            records = []
            for ref in record_refs.get(path, []):
                old = original_table.get(ref["record"])
                records.append(dict(ref, original_same=bool(old) and any(a["path"] == path for a in old["assets"])))
            name = PurePosixPath(engine).name
            owners = {n["provider"]["mod"] for n in parents} | {classic_table[r["record"]]["mod"] for r in records}
            same_name = sorted(classic.basenames.get(name, []))
            findings.append(dict(
                path=path, engine_path=engine, kinds=kinds, provider=classic.winners.get(engine),
                original_resolves=engine in original.winners,
                nifs=parents, records=records,
                monsters=sorted(reach[path]), covered_cases=sorted(reach[path] & covered),
                same_mod_candidates=[key for key in same_name if classic.winners[key]["mod"] in owners],
                same_name_classic=same_name,
                same_name_original=sorted(original.basenames.get(name, []))))
    finally:
        classic.close(); original.close()
    result = dict(schema=1, inventory_fingerprint=fingerprint, monsters=len(monsters), covered_cases=len(covered),
                  reached_paths=len(reach), findings=findings)
    out.mkdir(parents=True, exist_ok=True)
    inv.save(out / "scan.json", result)
    (out / "scan.md").write_text(render(result), encoding="utf-8")
    return result


def shown(path: str) -> str:
    return "".join(c if ord(c) >= 0x20 else f"\\x{ord(c):02x}" for c in path)


SECTIONS = (
    ("Unresolved, a file of the same name ships in the referencing mod", lambda f: "unresolved" in f["kinds"] and f["same_mod_candidates"]),
    ("Unresolved absolute or control-byte paths", lambda f: "unresolved" in f["kinds"] and {"absolute", "control-byte", "no-extension"} & set(f["kinds"])),
    ("Unresolved, no same-mod file", lambda f: "unresolved" in f["kinds"]),
    ("Resolves after the game drops the path through Data", lambda f: True),
)


def render(result) -> str:
    lines = ["# Asset path scan", "",
             (f"{result['monsters']} creature bases from inventory `{result['inventory_fingerprint'][:16]}`, "
              f"{result['covered_cases']} of them in sweep cases, {result['reached_paths']} reached paths, "
              f"{len(result['findings'])} findings. Every finding names the referencing NIF block and slot or record field, "
              "and whether the 1.5.3 lane's copy holds the same string."), ""]
    left = list(result["findings"])
    for title, test in SECTIONS:
        rows, left = [f for f in left if test(f)], [f for f in left if not test(f)]
        lines += [f"## {title} ({len(rows)})", "",
                  "| Path | Kinds | Referenced by | 1.5.3 same | Bases | Case bases | Candidates |", "|---|---|---|---|---|---|---|"]
        for f in rows:
            refs = [f"{n['nif']} b{n['block']} {n['block_type']} s{n['slot']}" for n in f["nifs"]]
            refs += [f"{r['record']} {r['edid']} {r['type']}.{r['field']}" for r in f["records"]]
            same = {n["original_has_string"] for n in f["nifs"]} | {r["original_same"] for r in f["records"]}
            candidates = f["same_mod_candidates"] or f["same_name_classic"]
            lines.append("| `{}` | {} | {} | {} | {} | {} | {} |".format(
                shown(f["path"]), ", ".join(f["kinds"]),
                "<br>".join(f"`{shown(r)}`" for r in refs[:4]) + (f"<br>+{len(refs) - 4}" if len(refs) > 4 else ""),
                "yes" if same == {True} else "no" if same == {False} else "mixed",
                len(f["monsters"]), f"{len(f['covered_cases'])} " + " ".join(f"`{c}`" for c in f["covered_cases"][:3]),
                ("same mod: " if f["same_mod_candidates"] else "") + "<br>".join(f"`{c}`" for c in candidates[:3])
                + (f" +{len(candidates) - 3}" if len(candidates) > 3 else "")))
        lines.append("")
    return "\n".join(lines)


COLLISION_OUT = ROOT / ".scratch/collision-audit"
FIXED_COLLISION = (
    ("meshes/mlq/venomsac.nif", "venom sac"),
    ("meshes/armor/majorasmask/stone mask/stonemaskgnd.nif", "Stone Mask"),
    ("meshes/weapons/hylian/gerudo/serpentsword/ophidian_swordostatue.nif", "Ophidian statue"),
)


def forward_finding(path, data, records):
    """A mesh the report should list, or None when every collision reference points earlier."""
    from tools.fix.collision_order import later_refs
    refs = later_refs(data)
    if not refs:
        return None
    return dict(path=path, refs=refs, referenced=bool(records), records=list(records))


def collision_scan(inventory: Path, out: Path):
    """Winning meshes in the release layout, including sweep meshes and active plugin archives."""
    from tools.fix.collision_order import later_refs
    monsters, fingerprint = load_inventory(inventory)
    sweep = defaultdict(set)
    for monster in monsters:
        for root in monster["roots"]:
            if root.casefold().endswith(".nif"):
                sweep[root.casefold()].add(monster["id"])
    layout = scripts.release(MAIN, "1. Elder Souls")
    classic = Resolver(layout)
    started = time.perf_counter()
    table, _, record_errors = inv.records(layout)
    record_refs = defaultdict(list)
    for key, row in table.items():
        for asset in row["assets"]:
            if asset["path"].endswith(".nif"):
                record_refs[asset["path"]].append(dict(
                    record=key, type=row["type"], edid=row["edid"], field=asset["field"], plugin=row["provider_plugin"]))
    record_seconds = time.perf_counter() - started
    findings, errors, fixed = [], [], {}
    scanned = 0
    nif_started = time.perf_counter()
    try:
        for key in sorted(path for path in classic.winners if path.endswith(".nif")):
            scanned += 1
            winner = classic.winners[key]
            try:
                data = classic.read(key)
                refs = later_refs(data)
            except Exception as exc:
                errors.append(dict(path=key, error=f"{type(exc).__name__}: {exc}"[:200]))
                if key in {path for path, _ in FIXED_COLLISION}:
                    fixed[key] = dict(path=key, present=True, clean=False, provider=winner["mod"], kind=winner["kind"], error=errors[-1]["error"])
                continue
            digest = hashlib.sha256(data).hexdigest()
            records = record_refs.get(key, [])
            bases = len(sweep.get(key, ()))
            if key in {path for path, _ in FIXED_COLLISION}:
                fixed[key] = dict(path=key, present=True, clean=not refs, provider=winner["mod"], kind=winner["kind"],
                                  sha256=digest, refs=refs, records=len(records), sweep_bases=bases)
            if refs:
                row = forward_finding(key, data, records)
                row.update(provider=winner["mod"], kind=winner["kind"], sha256=digest, sweep_bases=bases)
                findings.append(row)
        sweep_present = sum(path in classic.winners for path in sweep)
    finally:
        classic.close()
    for path, name in FIXED_COLLISION:
        fixed.setdefault(path, dict(path=path, name=name, present=False, clean=False))
        fixed[path]["name"] = name
    nif_seconds = time.perf_counter() - nif_started
    result = dict(
        schema=1, inventory_fingerprint=fingerprint, monsters=len(monsters),
        scanned=scanned, sweep_roots=len(sweep), sweep_present=sweep_present,
        parse_errors=errors, record_errors=len(record_errors),
        seconds=round(record_seconds + nif_seconds, 1), record_seconds=round(record_seconds, 1), nif_seconds=round(nif_seconds, 1),
        fixed=[fixed[path] for path, _ in FIXED_COLLISION],
        findings=sorted(findings, key=lambda row: (not row["referenced"], row["path"])))
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    (out / "report.md").write_text(render_collision(result), encoding="utf-8")
    return result


def render_collision(result) -> str:
    fixed = result["fixed"]
    clean = [row for row in fixed if row.get("clean")]
    lines = ["# Collision reference audit", "",
             "Goal: flag any NIF whose collision block references a later block, so the next occurrence shows on the first look.",
             "",
             "A collision object, rigid body, list shape, or MOPP shape that references a later block crashes Skyrim SE at load or in the physics job. Every vanilla collision reference points to an earlier block. The scan reads the winning file for each mesh.",
             "",
             "## Scope", "",
             (f"Scanned {result['scanned']} winning `.nif` files in the 1. Elder Souls layout in {result['seconds']} seconds. "
              "That set is every mesh the release resolves, so it includes the sweep inventory's meshes and every mesh in a mounted archive. "
              "Loose files win over archives."),
             (f"Sweep inventory `{result['inventory_fingerprint'][:16]}` names {result['sweep_roots']} mesh roots, "
              f"{result['sweep_present']} of them present. Parse failures: {len(result['parse_errors'])}. "
              f"Forward references: {len(result['findings'])}. Record decode errors: {result['record_errors']}."),
             ""]
    objects = {"bhkCollisionObject", "bhkNPCollisionObject", "bhkSPCollisionObject", "bhkBlendCollisionObject"}
    body = [row for row in result["findings"] if any(ref["kind"] not in objects for ref in row["refs"])]
    object_only = [row for row in result["findings"] if row not in body]
    lines += ["",
              (f"{len(body)} meshes store a rigid body before the shape it references. "
               f"{sum(row['referenced'] for row in body)} of those are named by an active plugin. "
               f"{len(object_only)} store only a collision object before its body. "
               f"{sum(row['referenced'] for row in object_only)} of those are named by an active plugin."),
              ""]
    lines += ["## Fixed meshes", ""]
    if len(clean) == len(fixed):
        lines.append("The venom sac, Stone Mask, and Ophidian statue are clean. Each winning file has no collision reference to a later block.")
    else:
        lines.append("Not every previously fixed mesh is clean in the winning file.")
    lines += ["", "| Mesh | Winner | SHA-256 | Plugin records | Sweep bases |", "|---|---|---|---|---|"]
    for row in fixed:
        status = "missing" if not row.get("present") else row["provider"] + " (" + row["kind"] + ")"
        digest = row.get("sha256", row.get("error", ""))
        lines.append(f"| `{row['path']}` {row['name']} | {status} | `{digest}` | {row.get('records', '')} | {row.get('sweep_bases', '')} |")
    lines.append("")
    referenced = [row for row in result["findings"] if row["referenced"]]
    unreferenced = [row for row in result["findings"] if not row["referenced"]]
    lines += [f"## Referenced by an active plugin ({len(referenced)})", ""]
    lines += _collision_table(referenced)
    lines += ["", f"## Not referenced by an active plugin ({len(unreferenced)})", ""]
    lines += _collision_table(unreferenced)
    if result["parse_errors"]:
        lines += ["", f"## Parse failures ({len(result['parse_errors'])})", ""]
        for row in result["parse_errors"][:20]:
            lines.append(f"- `{row['path']}` {row['error']}")
        if len(result["parse_errors"]) > 20:
            lines.append(f"- {len(result['parse_errors']) - 20} more")
    lines += ["", "Regenerate with `python tools/audit/asset_paths.py --collision`.", ""]
    return "\n".join(lines)


def _collision_table(rows) -> list[str]:
    if not rows:
        return ["None.", ""]
    lines = ["| Mesh | Winner | Plugins | Records | Sweep bases | References |", "|---|---|---|---|---|---|"]
    for row in rows:
        plugins = sorted({ref["plugin"] for ref in row["records"]})
        refs = "<br>".join(f"{ref['kind']} {ref['block']} references {ref['child']} {ref['child_kind'] or 'missing'}" for ref in row["refs"])
        lines.append("| `{}` | {} ({}) | {} | {} | {} | {} |".format(
            row["path"], row["provider"], row["kind"], "<br>".join(plugins[:4]) + (f"<br>+{len(plugins) - 4}" if len(plugins) > 4 else ""),
            len(row["records"]), row["sweep_bases"], refs))
    return lines + [""]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, default=SWEEP / "inventory.json")
    parser.add_argument("--cases", type=Path, default=SWEEP / "cases.json")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--collision", action="store_true", help="report collision references to a later block")
    parser.add_argument("--collision-out", type=Path, default=COLLISION_OUT)
    args = parser.parse_args()
    if args.collision:
        result = collision_scan(args.inventory, args.collision_out)
        print(json.dumps(dict(scanned=result["scanned"], findings=len(result["findings"]),
                              referenced=sum(row["referenced"] for row in result["findings"]),
                              fixed_clean=sum(row.get("clean") for row in result["fixed"]),
                              report=str(args.collision_out / "report.md"))))
        return
    result = scan(args.inventory, args.cases, args.out)
    print(json.dumps(dict(findings=len(result["findings"]), reached=result["reached_paths"], report=str(args.out / "scan.md"))))


if __name__ == "__main__":
    main()
