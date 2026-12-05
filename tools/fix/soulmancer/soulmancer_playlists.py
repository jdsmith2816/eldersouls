"""Repair the General Patch combat playlists for Soulmancer's Merged Soundtrack 4.11 and its non-Bruma add-on 3.86.

Usage: python tools/fix/soulmancer/soulmancer_playlists.py [--gp-in PLUGIN] [--out DIR]

4.11 deletes the sixteen "2.0" Elder Songs track records (005C0B-005C1A). Three of them sit in the General
Patch's MUSCombat and MUSCombatBoss arrays. Each maps to its "3.0" record, which plays the same song from the
file The Elder Songs 3.1.2 installs; a 2.0 entry is replaced by its successor, or dropped when the array already
holds the successor. Only TNAM of those two records changes, so the edit composes with other General Patch
scripts in any order: pass the previous script's output as --gp-in.

Reads the installed originals in the lane and the two archives in MO2/downloads; writes only --out. Fails unless
every check passes: record-level diff, reference resolution, no removed-track reference left in any active
plugin that masters the soundtrack, and the successor/dropped audio claims.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "reconstruct"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from esp_edit import Plugin
from paths import DOWNLOADS, ROOT
from wjlib import BsaReader
from monsters.install import MERGED, merged_input

SOUNDTRACK = "Soulmancer Soundtrack - NoVindDun.esp"
BRUMA = "Soul Music Bruma Expansion.esp"
ARCHIVES = {
    SOUNDTRACK: ("Soulmancer's Merged Soundtrack-22551-4-11-1764106870.7z",
                 "67e28f466dd667861d25489b628d609a406007890dcc0b7b9fc92fd0f5fd872c", f"Soulmancer Soundtrack/{SOUNDTRACK}"),
    BRUMA: ("Bruma OST Add On (for NON Bruma users)-22551-3-86-1764107015.7z",
            "2210898dcf5d03f6b032d8702f0b2ffce009d408d5bca043c9d80acc98635a4b", f"Soulmancer Soundtrack Bruma Expansion/{BRUMA}"),
}
# Installed 1.5.3 inputs (lane-relative), pinned so a changed lane cannot silently change the result.
GENERAL_PATCH = "mods/Elder Souls - Patches/Elder Souls - General Patch.esp"
ORIGINALS = {
    GENERAL_PATCH: "0ae7a5f0c524dc62",
    f"mods/Soulmancer Music Merge/{SOUNDTRACK}": "fed5417528dc8649",
    f"mods/Soulmancer Music Merge - Bruma AddOn/{BRUMA}": "d7e1aabbec32d438",
    "mods/Monsters Merged - Patches/optional/Monsters Merged - Soulmancer Music Patch.esp": "8cd916db64b6dc76",
}
DEPENDENTS = [MERGED,
              "mods/Monsters Merged - Patches/optional/Monsters Merged - Soulmancer Music Patch.esp",
              "mods/Elder Souls - Patches/Synthesis.esp"]
OWNED = {0x03418E: "MUSCombat", 0x0D777A: "MUSCombatBoss"}  # Skyrim.esm MUSC records this script edits
# Removed 2.0 record -> 3.0 record playing the same Elder Songs song (soundtrack-local FormIDs).
SUCCESSOR = {
    0x005C0C: 0x005C6B,  # TES_MUSCombatBoss_Dragonborn2.0 -> TES_MUSCombatBoss_Dragonborn30
    0x005C14: 0x005C6D,  # ..._With_the_Power_of_Thousand_Voices2.0 -> ..._With_The_Power_Of_Thousand_Voices30
    0x005C11: 0x005C6C,  # TES_MUSCombat_Let_The_Iron_Sing2.0 -> TES_MUSCombat_Let_The_Iron_Sing30
}
ELDER_SONGS = "mods/The Elder Songs"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Loaded:
    """A parsed plugin with canonical (origin plugin lowercased, local FormID) record keys."""

    def __init__(self, path, name=None):
        self.path, self.plugin = path, Plugin(path)
        self.name = name or path.name
        self.files = [m.lower() for m in self.plugin.masters] + [self.name.lower()]
        self.records = {self.key(r.fid): r for r in self.plugin.records()}

    def key(self, fid):
        return self.files[min(fid >> 24, len(self.files) - 1)], fid & 0xFFFFFF

    def fid(self, origin, local):
        return self.files.index(origin.lower()) << 24 | local

    def tnam(self, record):
        data = record.get(b"TNAM") or b""
        return list(struct.unpack(f"<{len(data) // 4}I", data))


def extract(archive_dir, work):
    out = {}
    for name, (archive, digest, member) in ARCHIVES.items():
        path = archive_dir / archive
        if sha(path) != digest:
            raise ValueError(f"Archive hash differs: {path}")
        subprocess.run(["7z", "e", "-y", f"-o{work}", str(path), member], check=True, capture_output=True)
        out[name] = Loaded(work / name)
    return out


def repair(gp, soundtrack_index):
    """Map each removed 2.0 entry to its successor; drop it when the array already holds the successor."""
    changes = []
    for local, edid in OWNED.items():
        record = gp.records[("skyrim.esm", local)]
        before = gp.tnam(record)
        present = {fid & 0xFFFFFF for fid in before if fid >> 24 == soundtrack_index}
        after = []
        for fid in before:
            old = fid & 0xFFFFFF
            if fid >> 24 != soundtrack_index or old not in SUCCESSOR:
                after.append(fid)
                continue
            new = SUCCESSOR[old]
            action = "dropped (successor already listed)" if new in present else "replaced"
            if new not in present:
                after.append(soundtrack_index << 24 | new)
                present.add(new)
            changes.append({"record": edid, "removed": f"{old:06X}", "successor": f"{new:06X}", "action": action})
        if after != before:
            record.set(b"TNAM", struct.pack(f"<{len(after)}I", *after))
    return changes


def removed_references(loaded, removed):
    """Every 4-byte window that decodes to a removed soundtrack record. Untyped, so zero hits is a proof."""
    if SOUNDTRACK.lower() not in loaded.files[:-1]:
        return []
    index = loaded.files.index(SOUNDTRACK.lower())
    hits = []
    for record in loaded.plugin.records():
        for tag, data in record.subs:
            for offset in range(len(data) - 3):
                value = struct.unpack_from("<I", data, offset)[0]
                if value >> 24 == index and value & 0xFFFFFF in removed:
                    hits.append(f"{record.type} {record.fid:08X} {tag.decode()}+{offset}: {value & 0xFFFFFF:06X}")
    return hits


def verify_diff(before_path, after_path, changes):
    before, after = Loaded(before_path, Path(GENERAL_PATCH).name), Loaded(after_path)
    if before.plugin.header.raw != after.plugin.header.raw:
        raise ValueError("Plugin header changed")
    if set(before.records) != set(after.records):
        raise ValueError("Record set changed")
    changed = sorted(k for k in before.records if before.records[k].raw != after.records[k].raw)
    allowed = {("skyrim.esm", local) for local in OWNED}
    if not set(changed) <= allowed:
        raise ValueError(f"Unowned records changed: {set(changed) - allowed}")
    index = before.files.index(SOUNDTRACK.lower())
    stale = {index << 24 | old for old in SUCCESSOR}
    for key in changed:
        b, a = before.records[key], after.records[key]
        if [(t, d) for t, d in b.subs if t != b"TNAM"] != [(t, d) for t, d in a.subs if t != b"TNAM"]:
            raise ValueError(f"Fields other than TNAM changed in {key}")
        added = {index << 24 | int(c["successor"], 16) for c in changes
                 if c["record"] == OWNED[key[1]] and c["action"] == "replaced"}
        kept = [f for f in before.tnam(b) if f not in stale]
        if stale & set(before.tnam(a)) or [f for f in before.tnam(a) if f not in added] != kept:
            raise ValueError(f"TNAM of {key} is not the original with only the 2.0 entries repaired")
    return [OWNED[k[1]] for k in changed]


def plugin_file(lane, name, new):
    """Winning provider of a master: the new soundtrack plugins, else the highest-priority enabled mod, else the game."""
    if name.lower() in {k.lower() for k in new}:
        return next(v for k, v in new.items() if k.lower() == name.lower()).path
    modlist = (lane / "profiles" / "1. Elder Souls" / "modlist.txt").read_text(encoding="utf-8").splitlines()
    for line in modlist:
        if line.startswith("+") and (lane / "mods" / line[1:] / name).is_file():
            return lane / "mods" / line[1:] / name
    path = lane / "Stock Game" / "Data" / name
    if path.is_file():
        return path
    raise FileNotFoundError(name)


def verify_references(lane, gp, new):
    """Every track in the owned arrays is a MUST record in its winning origin plugin."""
    cache, missing = {}, []
    for local, edid in OWNED.items():
        for fid in gp.tnam(gp.records[("skyrim.esm", local)]):
            origin, track = gp.key(fid)
            if origin not in cache:
                own = origin == gp.name.lower()
                cache[origin] = gp if own else Loaded(plugin_file(lane, gp.plugin.masters[fid >> 24], new))
            record = cache[origin].records.get((origin, track))
            if record is None or record.type != "MUST":
                missing.append(f"{edid}: {origin}|{track:06X}")
    if missing:
        raise ValueError(f"Unresolved tracks: {missing}")


def verify_dependents(lane, removed, new_soundtrack):
    """No active dependent references a removed track; their cell/world music fields name live MUSC records."""
    result = {}
    for rel in DEPENDENTS:
        loaded = Loaded(lane / rel)
        hits = removed_references(loaded, removed)
        music = [loaded.key(struct.unpack("<I", d)[0]) for r in loaded.plugin.records()
                 for t, d in r.subs if t in (b"XCMO", b"ZNAM") and len(d) == 4]
        stale = [k for k in music if k[0] == SOUNDTRACK.lower()
                 and getattr(new_soundtrack.records.get(k), "type", None) != "MUSC"]
        if hits or stale:
            raise ValueError(f"{rel}: removed-track references {hits}, unresolved music types {stale}")
        result[Path(rel).name] = {"soundtrackMusicFields": sum(k[0] == SOUNDTRACK.lower() for k in music),
                                  "removedTrackReferences": 0}
    return result


def music_files(lane):
    """Lowercased music paths from enabled mods (loose and BSA) and the game's BSAs, without extensions."""
    found = set()
    modlist = (lane / "profiles" / "1. Elder Souls" / "modlist.txt").read_text(encoding="utf-8").splitlines()
    roots = [lane / "mods" / line[1:] for line in modlist if line.startswith("+")]
    for root in roots:
        if not root.is_dir():
            continue
        for music in root.glob("[mM][uU][sS][iI][cC]"):
            found.update(str(p.relative_to(root)).lower().rsplit(".", 1)[0] for p in music.rglob("*") if p.is_file())
        archives = list(root.glob("*.bsa"))
        for archive in archives:
            found.update(f.rsplit(".", 1)[0] for f in BsaReader(archive).files if f.startswith("music\\"))
    for archive in (lane / "Stock Game" / "Data").glob("*.bsa"):
        found.update(f.rsplit(".", 1)[0] for f in BsaReader(archive).files if f.startswith("music\\"))
    return found


def track_file(record):
    path = record.text(b"ANAM").lower().replace("/", "\\").lstrip("\\")
    return (path[5:] if path.startswith("data\\") else path).rsplit(".", 1)[0]


def verify_audio(lane, old_soundtrack, new_soundtrack):
    """Each removed 2.0 entry had no audio file in the 1.5.3 install; each successor's file is The Elder Songs'."""
    files = music_files(lane)
    elder = {str(p.relative_to(lane / ELDER_SONGS)).lower().rsplit(".", 1)[0]
             for p in (lane / ELDER_SONGS).rglob("*.xwm")}
    rows = []
    for old, new in SUCCESSOR.items():
        dropped = old_soundtrack.records[(SOUNDTRACK.lower(), old)]
        successor = new_soundtrack.records[(SOUNDTRACK.lower(), new)]
        if track_file(dropped) in files or track_file(successor) not in elder:
            raise ValueError(f"Audio claim fails for {old:06X} -> {new:06X}")
        rows.append({"removed": f"{old:06X}", "removedEditorId": dropped.text(b"EDID"), "removedFile": track_file(dropped),
                     "successor": f"{new:06X}", "successorEditorId": successor.text(b"EDID"),
                     "successorFile": track_file(successor)})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lane", type=Path, default=ROOT / "MO2")
    parser.add_argument("--downloads", type=Path, default=DOWNLOADS)
    parser.add_argument("--gp-in", type=Path, help="General Patch to edit (default: the lane's pinned original)")
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch" / "groupb" / "soulmancer" / "out")
    args = parser.parse_args()
    lane = args.lane.resolve()
    for rel, prefix in ORIGINALS.items():
        if not sha(lane / rel).startswith(prefix):
            raise ValueError(f"Installed original changed: {rel}")
    merged_input(lane)
    gp_in = (args.gp_in or lane / GENERAL_PATCH).resolve()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        new = extract(args.downloads, Path(work))
        old_soundtrack = Loaded(lane / f"mods/Soulmancer Music Merge/{SOUNDTRACK}")
        removed = {k[1] for k in old_soundtrack.records if k not in new[SOUNDTRACK].records}
        if not set(SUCCESSOR) <= removed or any((SOUNDTRACK.lower(), v) not in new[SOUNDTRACK].records
                                                for v in SUCCESSOR.values()):
            raise ValueError("The successor table no longer matches the soundtrack plugins")
        gp = Loaded(gp_in, Path(GENERAL_PATCH).name)
        changes = repair(gp, gp.files.index(SOUNDTRACK.lower()))
        staged = Path(work) / Path(GENERAL_PATCH).name
        gp.plugin.save(staged)
        changed = verify_diff(gp_in, staged, changes)
        patched = Loaded(staged)
        leftovers = removed_references(patched, removed)
        if leftovers:
            raise ValueError(f"General Patch still references removed tracks: {leftovers}")
        verify_references(lane, patched, new)
        target = out / staged.name
        report = {
            "input": str(gp_in), "output": str(target), "sha256": sha(staged),
            "ownedRecords": {f"Skyrim.esm|{k:06X}": v for k, v in OWNED.items()},
            "changedRecords": changed, "changes": changes,
            "successors": verify_audio(lane, old_soundtrack, new[SOUNDTRACK]),
            "removedSoundtrackRecords": sorted(f"{k:06X}" for k in removed),
            "dependents": verify_dependents(lane, removed, new[SOUNDTRACK]),
        }
        pending = target.with_name(target.name + ".pending")
        shutil.copyfile(staged, pending)
        pending.replace(target)
    (out / "soulmancer-playlists.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Wrote {target.name}: {len(changes)} entries repaired in {', '.join(changed) or 'no records'}")


if __name__ == "__main__":
    main()
