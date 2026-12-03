"""Generate Classic's package and quest plugins without reading the originals as build inputs."""
from __future__ import annotations

import argparse
import hashlib
import json
import mmap
from pathlib import Path
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from paths import MO2, GAME
from esp_edit import _subrecords

PROJECT = Path(__file__).parent / "ClassicPlugins"
MANNEQUIN = "MannequinStayPut.esp"
QUESTS = "Miscellaneous Quests...as Miscellaneous Quests.esp"


def scan(path: Path, wanted: set[tuple[str, int]]) -> tuple[list[str], set[tuple[str, int]]]:
    with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        header_size = struct.unpack_from("<I", data, 4)[0]
        masters = [d.rstrip(b"\0").decode("cp1252")
                   for tag, d in _subrecords(data[24:24 + header_size]) if tag == b"MAST"]
        owners = [name.lower() for name in masters + [path.name]]
        found = set()
        at = 24 + header_size
        while at < len(data):
            tag = data[at:at + 4]
            size = struct.unpack_from("<I", data, at + 4)[0]
            if tag == b"GRUP":
                # Only PACK and QUST top-level groups can contain our records.
                group_type = struct.unpack_from("<I", data, at + 12)[0]
                if group_type == 0 and data[at + 8:at + 12] not in (b"PACK", b"QUST"):
                    at += size
                else:
                    at += 24
                continue
            if tag in (b"PACK", b"QUST"):
                fid = struct.unpack_from("<I", data, at + 12)[0]
                if fid >> 24 < len(owners):
                    key = (owners[fid >> 24], fid & 0xFFFFFF)
                    if key in wanted:
                        found.add(key)
            at += size + 24
        return masters, found


def run(mode: str, request: Path) -> None:
    subprocess.run(["dotnet", "run", "--project", str(PROJECT), "--no-launch-profile", "--",
                    mode, str(request)], check=True, cwd=ROOT)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    output = ROOT / "plugins/dist"
    evidence_dir = ROOT / ".scratch/recreate"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    profile = MO2 / "profiles/1. Elder Souls"
    enabled = [line[1:] for line in (profile / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()
               if line.startswith("+")]
    active = {line[1:].lower() for line in (profile / "plugins.txt").read_text(encoding="utf-8-sig").splitlines()
              if line.startswith("*")}
    base = ["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"]
    active.update(name.lower() for name in base)
    order = [line for line in (profile / "loadorder.txt").read_text(encoding="utf-8-sig").splitlines()
             if line.lower() in active]
    order = [name for name in base if name.lower() not in {n.lower() for n in order}] + order
    if len({name.lower() for name in order}) != len(order):
        raise ValueError("Duplicate active load-order names")
    providers = {}
    for name in order:
        provider = next((MO2 / "mods" / mod / name for mod in enabled
                         if (MO2 / "mods" / mod / name).is_file()), GAME / "Data" / name)
        if not provider.is_file():
            raise FileNotFoundError(f"Missing active plugin {name}")
        providers[name.lower()] = provider
    specs = []
    for line in (PROJECT / "quests.tsv").read_text().splitlines():
        master, form_id, editor_id = line.split("\t")
        specs.append({"Master": master, "Id": int(form_id, 16), "EditorId": editor_id})
    if len(specs) != 37 or len({(r["Master"], r["Id"]) for r in specs}) != 37:
        raise ValueError("The specification must contain 37 unique quests")
    wanted = {(r["Master"].lower(), r["Id"]) for r in specs} | {("skyrim.esm", 0xD7510)}
    chains = {key: [] for key in wanted}
    headers = {}
    for index, name in enumerate(order):
        masters, records = scan(providers[name.lower()], wanted)
        headers[name.lower()] = masters
        for key in records:
            chains[key].append((index, name, providers[name.lower()]))
    quest_slot = next(i for i, name in enumerate(order) if name.lower() == QUESTS.lower())
    mannequin_slot = next(i for i, name in enumerate(order) if name.lower() == MANNEQUIN.lower())
    for target in specs:
        chain = chains[target["Master"].lower(), target["Id"]]
        previous = [entry for entry in chain if entry[0] < quest_slot]
        if not previous:
            raise ValueError(f"No pre-mod source for {target['EditorId']}")
        target["Source"] = str(previous[-1][2])
        target["Winner"] = str(chain[-1][2])
    mannequin_chain = chains["skyrim.esm", 0xD7510]
    source = next(entry[2] for entry in reversed(mannequin_chain) if entry[0] < mannequin_slot)
    original_mannequin = MO2 / "mods/Mannequins Stay Put" / MANNEQUIN
    original_quests = MO2 / "mods/Miscellaneous Quests...as Miscellaneous Quests" / QUESTS
    request = {
        "GameData": str(GAME / "Data"), "Output": str(output), "MannequinSource": str(source),
        "MannequinOriginal": str(original_mannequin), "QuestsOriginal": str(original_quests),
        "Targets": specs, "Evidence": str(evidence_dir / "records.json")
    }
    request["LoadOrder"] = order
    request_path = evidence_dir / "request.json"
    request_path.write_text(json.dumps(request, indent=2), encoding="utf-8")
    before = {path: hashlib.sha256(path.read_bytes()).hexdigest()
              for path in (original_mannequin, original_quests)}
    if not args.verify_only:
        run("generate", request_path)
    checked = subprocess.run(["dotnet", "run", "--project", str(PROJECT), "--no-launch-profile", "--",
                              "verify", str(request_path)], cwd=ROOT)
    positions = {name.lower(): i for i, name in enumerate(order)}
    replacements = {MANNEQUIN.lower(): output / "mannequinstayput" / MANNEQUIN,
                    QUESTS.lower(): output / "miscellaneousquests" / QUESTS}
    dependencies = []
    failures = []
    for name, path in replacements.items():
        masters, found = scan(path, wanted)
        headers[name] = masters
        for master in masters:
            resolved = master.lower() in positions and positions[master.lower()] < positions[name]
            dependencies.append({"plugin": name, "master": master, "resolvesBeforePlugin": resolved})
            if not resolved:
                failures.append(f"{name} master {master} is missing or loads too late")
    for name, masters in headers.items():
        if not any(master.lower() in replacements for master in masters):
            continue
        for master in masters:
            resolved = master.lower() in positions and positions[master.lower()] < positions[name]
            dependencies.append({"plugin": name, "master": master, "resolvesBeforePlugin": resolved})
            if not resolved:
                failures.append(f"Dependent {name} cannot resolve {master}")
    unchanged = all(hashlib.sha256(path.read_bytes()).hexdigest() == digest for path, digest in before.items())
    (evidence_dir / "integration.json").write_text(json.dumps({
        "instance": str(MO2), "profile": str(profile), "originalsUnchanged": unchanged,
        "originalSha256": {str(path): digest for path, digest in before.items()},
        "slotsZeroBased": {name: positions[name] for name in replacements},
        "dependencies": dependencies, "failures": failures,
        "generatedSha256": {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in replacements.values()}
    }, indent=2), encoding="utf-8")
    if not unchanged or failures or checked.returncode:
        raise SystemExit("Recreation verification failed. See .scratch/recreate/*.json")
    print("Generation, record comparison, and master resolution passed. No instance files were written.")


if __name__ == "__main__":
    main()
