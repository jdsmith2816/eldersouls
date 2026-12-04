"""Replace the Russian text in the DS3 Weapon Pack 1.1.5 plugins with English.

ds3_english_names.json maps "FORMID|TAG" to the English text per plugin. Sources:
  merge                   the record's text in New Equippables Merged.esp (the list's
                          original English SSE plugin, rebuilt byte-exact); only used when
                          the record type and EditorID match
  DS3 name from EditorID  weapons not in the merge, named from their EditorID
  translation             spells, perks, effects and projectiles not in the merge

Originals are backed up to ds3_russian_backup/ on the first run. Rerun after install.py
reinstalls the DS3 archive.
"""
import json
import shutil
from pathlib import Path

from esp_edit import Plugin

from paths import DATA, MO2, STATE_DIR, require_original

MOD = MO2 / "mods" / "Dark Souls 3 Weapon Pack" / "optional"
BACKUP = STATE_DIR / "ds3_russian_backup"


def main():
    require_original()
    mapping = json.loads((DATA / "ds3_english_names.json").read_text(encoding="utf-8"))
    BACKUP.mkdir(exist_ok=True)
    for name, entries in mapping.items():
        path = MOD / name
        if not (BACKUP / name).exists():
            shutil.copyfile(path, BACKUP / name)
        plugin = Plugin(BACKUP / name)
        by_fid = {r.fid: r for r in plugin.records()}
        for key, e in entries.items():
            fid, tag = key.split("|")
            rec = by_fid[int(fid, 16)]
            if rec.text(b"EDID") != e["edid"]:
                raise SystemExit(f"{name} {fid}: EditorID {rec.text(b'EDID')!r} != {e['edid']!r}")
            rec.set(tag.encode(), e["en"].encode("cp1252") + b"\0")
        plugin.save(path)
        print(f"{name}: {len(entries)} strings replaced")


if __name__ == "__main__":
    main()
