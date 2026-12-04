"""Keep MO2's left (mods) and right (plugins) panes intact while archives are still missing.

MO2 drops modlist.txt entries whose mod folder does not exist, and drops load-order
entries whose plugin file it cannot see, the first time it saves. This script:

  - creates an empty mod folder (with a meta.ini note) for every modlist.txt entry
    whose folder is missing;
  - writes a header-only dummy plugin, at the path the list would have installed it to,
    for every plugins.txt/loadorder.txt entry no enabled mod or Stock Game/Data provides.

Real installs overwrite the dummies (install.py writes to the same paths).
Dummies are listed in dummies.json. Rerunnable; it never overwrites an existing file.

usage: python placeholders.py
"""
import json
import struct
import zipfile
from collections import defaultdict
from pathlib import Path

from install import GAME, STATE_DIR, OUT, STATE_FILE, WABBAJACK, require_original
from wjlib import long_path

PLUGIN_EXTS = (".esp", ".esm", ".esl")
TES4_ESM, TES4_ESL = 0x1, 0x200


def dummy_plugin(name, note):
    """Minimal SSE plugin: a TES4 record with HEDR, author and description, no records."""
    ext = name.lower()[-4:]
    flags = TES4_ESM if ext == ".esm" else TES4_ESL if ext == ".esl" else 0
    if ext == ".esl":
        flags |= TES4_ESM
    sub = b""
    sub += b"HEDR" + struct.pack("<H", 12) + struct.pack("<fII", 1.7, 0, 0x800)
    for tag, text in ((b"CNAM", "RECONSTRUCTION DUMMY"), (b"SNAM", note[:500])):
        raw = text.encode("cp1252", "replace") + b"\0"
        sub += tag + struct.pack("<H", len(raw)) + raw
    return b"TES4" + struct.pack("<IIIIHH", len(sub), flags, 0, 0, 44, 0) + sub


def read_lines(path):
    if not path.exists():
        return []
    return [l.rstrip("\r\n") for l in path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
            if l.strip() and not l.startswith("#")]


def main():
    require_original()
    with zipfile.ZipFile(WABBAJACK) as z:
        ml = json.loads(z.read("modlist"))
    state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    archive_of = {}
    for a in state["archives"].values():
        for r in a["rows"]:
            archive_of[r["to"].lower()] = r["archive"]
    targets = defaultdict(list)  # plugin file name (lower) -> directive To paths
    for d in ml["Directives"]:
        to = d["To"]
        if to.lower().endswith(PLUGIN_EXTS):
            targets[to.rsplit("\\", 1)[-1].lower()].append(to)
    mods_missing_archives = defaultdict(set)
    for a in state["archives"].values():
        for r in a["rows"]:
            if r["status"] in ("archive_unavailable", "missing_in_archive") and r["to"].lower().startswith("mods\\"):
                mods_missing_archives[r["to"].split("\\")[1].lower()].add(r["archive"])

    created_mods, dummies, unresolved = [], [], []
    for profile in sorted((OUT / "profiles").iterdir()):
        if not profile.is_dir():
            continue
        entries = read_lines(profile / "modlist.txt")
        enabled = []
        for line in entries:
            flag, name = line[0], line[1:]
            if flag == "*":
                continue
            folder = OUT / "mods" / name
            if not folder.exists():
                folder.mkdir(parents=True)
                archives = sorted(mods_missing_archives.get(name.lower(), []))
                note = (f"RECONSTRUCTION PLACEHOLDER: archive missing ({', '.join(archives)})" if archives
                        else "RECONSTRUCTION PLACEHOLDER: this mod had no files in the Wabbajack list")
                if not name.endswith("_separator"):
                    (folder / "meta.ini").write_text(f"[General]\ncomments={note}\n", encoding="utf-8")
                created_mods.append(name)
            if flag == "+":
                enabled.append(name)

        visible = {p.name.lower() for p in (GAME / "Data").iterdir() if p.suffix.lower() in PLUGIN_EXTS}
        for name in enabled + ["../overwrite"]:
            folder = OUT / "mods" / name
            if folder.exists():
                visible |= {p.name.lower() for p in folder.iterdir() if p.is_file() and p.suffix.lower() in PLUGIN_EXTS}

        wanted = [l.lstrip("*") for l in read_lines(profile / "plugins.txt")] + read_lines(profile / "loadorder.txt")
        enabled_lower = {f"mods\\{n.lower()}\\" for n in enabled}
        for plugin in dict.fromkeys(wanted):
            if plugin.lower() in visible:
                continue
            cands = [t for t in targets.get(plugin.lower(), [])
                     if t.count("\\") == 2 and any(t.lower().startswith(e) for e in enabled_lower)]
            if not cands:
                in_disabled = any((OUT / t).exists() for t in targets.get(plugin.lower(), []))
                unresolved.append(f"{profile.name}: {plugin}" + (" (provided by a disabled mod, as in the original list)" if in_disabled else ""))
                continue
            to = cands[0]
            dest = OUT / to
            if dest.exists():
                continue
            note = f"Placeholder for {plugin}; source archive: {archive_of.get(to.lower(), 'unknown')}. Replace with the real file."
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(long_path(dest), "wb") as f:
                f.write(dummy_plugin(plugin, note))
            visible.add(plugin.lower())
            dummies.append({"profile": profile.name, "path": to, "archive": archive_of.get(to.lower())})

    prev = json.loads((STATE_DIR / "dummies.json").read_text(encoding="utf-8")) if (STATE_DIR / "dummies.json").exists() else []
    (STATE_DIR / "dummies.json").write_text(json.dumps(prev + dummies, indent=1), encoding="utf-8")
    print(f"mod folders created: {len(created_mods)}")
    for m in created_mods:
        print(f"  mods\\{m}")
    print(f"dummy plugins written: {len(dummies)}")
    for d in dummies:
        print(f"  {d['path']}  ({d['archive']})")
    if unresolved:
        print(f"plugins not provided by any enabled mod (no dummy written): {len(unresolved)}")
        for u in unresolved:
            print(f"  {u}")


if __name__ == "__main__":
    main()
