"""Stage and verify the ordered Classic archive repairs; --apply installs into a closed lane."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
sys.path.insert(0, str(Path(__file__).parent / "serana"))
from esp_edit import Plugin
from esp_raw import restore
from paths import MO2
from monsters.install import MERGED, merged_input

GP = "Elder Souls - General Patch.esp"
SYN = "Synthesis.esp"
PATCHES = "Elder Souls - Patches"
ROM = "Reliquary of Myth - Artifact Overhaul"
BEAST = "Beast Hair Horn Beard and Brow"
SOURCE_MODS = (ROM, "Serana Dialogue Add-On", "Wintersun - Serana Dialogue Add-On Patch",
               "Soulmancer Music Merge", "Soulmancer Music Merge - Bruma AddOn", BEAST)
MUTABLE = {PATCHES, "NPC Retextures Merged", "Relationship Dialogue Overhaul - BeastHHBB Patch",
           "Obscure's College of Winterhold - BeastHHBB Patch", "Monsters Merged"}
PROFILE = "profiles/1. Elder Souls"
ORDER = ("rom", "serana", "soulmancer", "beast")


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2), encoding="utf-8")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(*args, log=None):
    command = [str(arg) for arg in args]
    if log is None:
        subprocess.run(command, check=True)
    else:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("w", encoding="utf-8") as stream:
            subprocess.run(command, check=True, stdout=stream, stderr=subprocess.STDOUT)


def running():
    command = ("$ErrorActionPreference='Stop'; @(Get-CimInstance Win32_Process | "
               "Where-Object { $_.Name -match '^(ModOrganizer|Skyrim.*|DynDOLOD.*)\\.exe$' } | "
               "Select-Object Name,ProcessId,ExecutablePath) | ConvertTo-Json -Compress")
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                            check=True, capture_output=True, text=True)
    rows = json.loads(result.stdout.strip() or "[]")
    return [rows] if isinstance(rows, dict) else rows


def closed(lane=MO2):
    processes = [row for row in running() if not row.get("ExecutablePath") or
                 Path(row["ExecutablePath"]).resolve().is_relative_to(lane.resolve())]
    if processes:
        raise ValueError("Close this lane's MO2, Skyrim and DynDOLOD before applying: " + json.dumps(processes))


def junction(source, target):
    if target.exists():
        return
    if target.is_junction():
        target.rmdir()
    elif target.is_symlink():
        target.unlink()
    target.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(target), str(source.resolve())],
                       check=True, capture_output=True)
    else:
        target.symlink_to(source.resolve(), target_is_directory=True)


def refresh_monsters(lane, view, pins):
    source = lane / MERGED
    if not source.is_file():
        return
    provenance = merged_input(lane)
    target = view / MERGED
    folder = target.parent
    if folder.is_junction():
        folder.rmdir()
    elif folder.is_symlink():
        folder.unlink()
    if not folder.exists():
        folder.mkdir(parents=True)
        for child in source.parent.iterdir():
            if child.is_dir():
                junction(child, folder / child.name)
            else:
                shutil.copyfile(child, folder / child.name)
    elif not target.exists() or sha(target) != provenance["sha256"]:
        shutil.copyfile(source, target)
    pins[MERGED] = provenance["sha256"]
    dump(view / "upstream-inputs.json", {MERGED: provenance})


def originals(lane, work):
    view = work / "originals"
    marker = view / "inputs.json"
    if marker.exists():
        folders = [view, view / "mods"]
        folders += [view / "mods" / name for name in MUTABLE]
        for folder in folders:
            if folder.is_dir():
                for target in folder.iterdir():
                    if target.is_junction() or target.is_symlink():
                        junction(lane / target.relative_to(view), target)
        pins = json.loads(marker.read_text())
        refresh_monsters(lane, view, pins)
        for rel, digest in pins.items():
            if sha(view / rel) != digest:
                raise ValueError(f"Preserved original changed: {rel}")
        dump(marker, pins)
        return view
    view.mkdir(parents=True, exist_ok=True)
    profiles = view / PROFILE
    profiles.mkdir(parents=True, exist_ok=True)
    for name in ("modlist.txt", "plugins.txt", "loadorder.txt"):
        shutil.copyfile(lane / PROFILE / name, profiles / name)
    modlist = (profiles / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()
    modlist = [line for line in modlist if line[1:] not in {name + " (1.6.1170)" for name in SOURCE_MODS}]
    modlist = ["+" + line[1:] if line[1:] in SOURCE_MODS else line for line in modlist]
    (profiles / "modlist.txt").write_text("\n".join(modlist) + "\n", encoding="utf-8")
    for folder in (lane / "mods").iterdir():
        if not folder.is_dir():
            continue
        target = view / "mods" / folder.name
        if folder.name not in MUTABLE:
            junction(folder, target)
            continue
        target.mkdir(parents=True, exist_ok=True)
        for child in folder.iterdir():
            if child.is_dir():
                junction(child, target / child.name)
            else:
                shutil.copyfile(child, target / child.name)
    for name in ("Stock Game", "tools", "overwrite"):
        if (lane / name).is_dir():
            junction(lane / name, view / name)
    pins = {}
    for mod in MUTABLE | set(SOURCE_MODS):
        for path in (view / "mods" / mod).rglob("*"):
            if path.is_file() and path.suffix.lower() in {".esp", ".esm", ".esl"}:
                pins[path.relative_to(view).as_posix()] = sha(path)
    refresh_monsters(lane, view, pins)
    dump(marker, pins)
    return view


def records(path):
    plugin = Plugin(path)
    names = plugin.masters + [path.name]
    return plugin.masters, {(names[record.fid >> 24].casefold(), record.fid & 0xffffff): record.raw
                            for record in plugin.records()}


def parse_key(value):
    ident, owner = value.split(":", 1)
    return owner.casefold(), int(ident, 16)


def preserve(before, after, owned):
    restore(str(before), str(after), owned)
    masters, old = records(before)
    new_masters, new = records(after)
    if masters != new_masters:
        raise ValueError(f"Master order changed in {after}")
    for key in old.keys() | new.keys():
        if key not in owned and old.get(key) != new.get(key):
            raise ValueError(f"Unowned bytes changed in {after}: {key}")


def pipeline(view, work, gp, synthesis):
    expected = {}
    steps = work / "steps"
    rom = steps / "rom/out"
    run(sys.executable, ROOT / "tools/fix/rom/backport.py", "--instance", view,
        "--general-patch", gp, "--synthesis", synthesis, "--out", rom, log=work / "rom.log")
    general_owned = {("dawnguard.esm", 0x11BAD), ("skyrim.esm", 0x10FC12)}
    general_owned.update(("skyrim.esm", key) for key in (0xFEE35, 0xFEE37, 0xFEE39, 0xFEFBC))
    skeleton = {("reliquary of myth.esp", 0x2D9CC8)}
    for before, name, owned in ((gp, GP, general_owned), (synthesis, SYN, skeleton)):
        output = rom / PATCHES / name
        preserve(before, output, owned)
        generated = records(output)[1]
        expected[name] = {key: generated.get(key) for key in owned}
    gp, synthesis = rom / PATCHES / GP, rom / PATCHES / SYN
    serana = steps / "serana/out"
    run(sys.executable, ROOT / "tools/fix/serana/serana_rebase.py", "--lane", view,
        "--general-patch", gp, "--out", serana, "--state", steps / "serana/state", log=work / "serana.log")
    report = json.loads((serana / "report.json").read_text())
    owned = {parse_key(row["key"]) for row in report["merge"]["records"]}
    owned.update(parse_key(key) for key in report["merge"]["parentTopics"])
    preserve(gp, serana / GP, owned)
    generated = records(serana / GP)[1]
    expected[GP].update({key: generated.get(key) for key in owned})
    gp = serana / GP
    soul = steps / "soulmancer/out"
    run(sys.executable, ROOT / "tools/fix/soulmancer/soulmancer_playlists.py", "--lane", view,
        "--gp-in", gp, "--out", soul, log=work / "soulmancer.log")
    owned = {("skyrim.esm", 0x3418E), ("skyrim.esm", 0xD777A)}
    preserve(gp, soul / GP, owned)
    generated = records(soul / GP)[1]
    expected[GP].update({key: generated.get(key) for key in owned})
    gp = soul / GP
    beast = steps / "beast"
    run(sys.executable, ROOT / "tools/fix/BeastRebuild/rebuild.py", "--instance", view,
        "--general-patch", gp, "--synthesis", synthesis, "--out", beast, log=work / "beast.log")
    evidence = json.loads((beast / "records.json").read_text())
    for row in evidence["verification"]:
        name = row["plugin"]
        if name in (GP, SYN):
            owned = {parse_key(value) for value in row["owned"]}
            preserve(gp if name == GP else synthesis, beast / "out" / PATCHES / name, owned)
            generated = records(beast / "out" / PATCHES / name)[1]
            expected[name].update({key: generated.get(key) for key in owned})
    out = work / "out"
    shutil.copytree(rom, out, dirs_exist_ok=True)
    shutil.copytree(beast / "out", out, dirs_exist_ok=True)
    shutil.copytree(serana / "Scripts", out / PATCHES / "Scripts", dirs_exist_ok=True)
    verification = {}
    for name in (GP, SYN):
        final = out / PATCHES / name
        original = view / "mods" / PATCHES / name
        masters, baseline = records(original)
        final_masters, actual = records(final)
        if masters != final_masters:
            raise ValueError(f"Combined master list changed: {name}")
        for key in baseline.keys() | actual.keys() | expected[name].keys():
            desired = expected[name].get(key) if key in expected[name] else baseline.get(key)
            if actual.get(key) != desired:
                raise ValueError(f"Combined record ownership failed: {name} {key}")
        verification[name] = {"owned": len(expected[name]), "unownedByteIdentical": len(baseline.keys() - expected[name].keys())}
    dump(work / "ownership.json", verification)
    return out


def providers(lane):
    modlist = (lane / PROFILE / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()
    found = {}
    for folder in [lane / "overwrite", *(lane / "mods" / line[1:] for line in modlist if line.startswith("+")), lane / "Stock Game/Data"]:
        if folder.is_dir():
            for path in folder.iterdir():
                if path.suffix.lower() in {".esp", ".esm", ".esl"}:
                    found.setdefault(path.name.casefold(), path)
    names = ["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"]
    names += [line[1:] for line in (lane / PROFILE / "plugins.txt").read_text(encoding="utf-8-sig").splitlines() if line.startswith("*")]
    return [found[name.casefold()] for name in dict.fromkeys(names)]


def audit(paths, work, name):
    plan = work / (name + "-plan.json")
    output = work / (name + ".json")
    dump(plan, [str(path) for path in paths])
    run("dotnet", "run", "--project", ROOT / "tools/fix/GroupBVerify", "--", plan, output,
        log=work / (name + ".log"))
    return json.loads(output.read_text())


def staged_providers(view, out, work):
    paths = {path.name.casefold(): path for path in providers(view)}
    sys.path.insert(0, str(ROOT / "tools/upgrade"))
    import apply as upgrade
    manifest = tomllib.loads((ROOT / "tools/upgrade/manifest.toml").read_text())
    for entry in manifest["mod"]:
        if entry["name"] not in {name + " (1.6.1170)" for name in SOURCE_MODS}:
            continue
        archive = upgrade.find_archive(entry["nexus"]["mod"], entry["nexus"]["file"], "skyrimspecialedition")
        if archive is None:
            raise ValueError(f"Missing archive for {entry['name']}; run tools/upgrade/apply.py first")
        extracted = work / "archives" / str(entry["nexus"]["file"])
        extracted.mkdir(parents=True, exist_ok=True)
        run("7z", "x", "-y", archive, f"-o{extracted}", log=work / (str(entry["nexus"]["file"]) + ".log"))
        for dest, path in upgrade.select(extracted, entry.get("files")).items():
            if "/" not in dest and Path(dest).suffix.lower() in {".esp", ".esm", ".esl"}:
                renamed = work / "sources" / entry["name"] / dest
                renamed.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, renamed)
                paths[Path(dest).name.casefold()] = renamed
    for mod in out.iterdir():
        for path in mod.iterdir():
            if path.is_file() and path.suffix.lower() in {".esp", ".esm", ".esl"}:
                paths[path.name.casefold()] = path
    return list(paths.values())


def hashes(out):
    return {path.relative_to(out).as_posix(): sha(path) for path in sorted(out.rglob("*")) if path.is_file()}


def install_plan(lane, out):
    rows = []
    for path in sorted(out.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(out)
        mod = rel.parts[0]
        if mod in (ROM, BEAST):
            mod += " (1.6.1170)"
        target = lane / "mods" / mod / Path(*rel.parts[1:])
        rows.append((path, target))
    return rows


def install(lane, out, apply):
    if apply:
        closed(lane)
        for name in SOURCE_MODS:
            if not (lane / "mods" / (name + " (1.6.1170)") / "meta.ini").exists():
                raise ValueError("Install the source archives with tools/upgrade/apply.py before applying")
    for source, target in install_plan(lane, out):
        changed = not target.exists() or sha(source) != sha(target)
        if changed:
            print(f"{'install' if apply else 'would install'} {target.relative_to(lane)}")
        if not apply or not changed:
            continue
        backup = ROOT / ".scratch/groupb/backup" / target.relative_to(lane)
        if target.exists():
            backup.parent.mkdir(parents=True, exist_ok=True)
            digest_backup = backup.with_name(backup.name + "." + sha(target))
            if not digest_backup.exists():
                shutil.copyfile(target, digest_backup)
        target.parent.mkdir(parents=True, exist_ok=True)
        pending = target.with_name(target.name + ".groupb-pending")
        shutil.copyfile(source, pending)
        pending.replace(target)
        if sha(target) != sha(source):
            raise ValueError(f"Installed bytes differ: {target}")


def apply_staged(lane, work):
    report = json.loads((work / "report.json").read_text())
    out = work / "first/out"
    if report["lane"] != str(lane) or not report["rerunByteIdentical"] or report["newReferenceProblems"]:
        raise ValueError("Staged output is not verified for this lane")
    if hashes(out) != report["outputs"]:
        raise ValueError("Staged output changed after verification")
    for source, target in install_plan(lane, out):
        current = sha(target) if target.exists() else None
        if current not in (report["installationBaseline"][target.relative_to(lane).as_posix()], sha(source)):
            raise ValueError(f"Installed input changed after staging: {target}")
    install(lane, out, True)
    report["applied"] = True
    dump(work / "report.json", report)
    print(f"Applied {len(report['outputs'])} verified staged files")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lane", type=Path, default=MO2)
    parser.add_argument("--work", type=Path, default=ROOT / ".scratch/groupb/combined")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply-staged", action="store_true", help="Install verified staging without rebuilding; refuse changed inputs")
    parser.add_argument("--audit-only", action="store_true", help="Audit the installed lane without rebuilding")
    args = parser.parse_args()
    lane, work = args.lane.resolve(), args.work.resolve()
    if not work.is_relative_to(ROOT / ".scratch"):
        parser.error("--work must be under .scratch")
    if args.apply_staged:
        apply_staged(lane, work)
        return
    if args.apply:
        closed(lane)
    if args.audit_only:
        result = audit(providers(lane), work, "applied-references")
        print(f"Installed reference audit: {len(result['problems'])} problems; {work / 'applied-references.json'}")
        raise SystemExit(bool(result["problems"]))
    view = originals(lane, work)
    out = pipeline(view, work / "first", view / "mods" / PATCHES / GP, view / "mods" / PATCHES / SYN)
    rerun = pipeline(view, work / "rerun", out / PATCHES / GP, out / PATCHES / SYN)
    first_hashes = hashes(out)
    if first_hashes != hashes(rerun):
        raise ValueError("Rerun outputs are not byte-identical")
    baseline = audit(providers(view), work, "baseline-references")
    final = audit(staged_providers(view, out, work), work, "staged-references")
    old_problems = {json.dumps(row, sort_keys=True) for row in baseline["problems"]}
    regressions = [row for row in final["problems"] if json.dumps(row, sort_keys=True) not in old_problems]
    report = {"order": ORDER, "outputs": first_hashes, "rerunByteIdentical": True,
              "ownership": json.loads((work / "first/ownership.json").read_text()),
              "baselineReferenceProblems": len(baseline["problems"]),
              "combinedReferenceProblems": len(final["problems"]), "newReferenceProblems": regressions,
              "lane": str(lane), "installationBaseline": {
                  target.relative_to(lane).as_posix(): sha(target) if target.exists() else None
                  for _, target in install_plan(lane, out)}, "applied": False}
    dump(work / "report.json", report)
    if regressions:
        raise ValueError(f"{len(regressions)} new reference problems; see {work / 'report.json'}")
    install(lane, out, args.apply)
    report["applied"] = args.apply
    dump(work / "report.json", report)
    print(f"{'Applied' if args.apply else 'Staged'} {len(first_hashes)} files; rerun byte-identical; "
          f"{len(regressions)} new reference problems ({len(final['problems'])} total)")


if __name__ == "__main__":
    main()
