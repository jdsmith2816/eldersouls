"""Search local folders for archives the list still lacks an exact copy of.

Candidates are matched by exact byte size, then confirmed by Wabbajack hash. Confirmed
files are hard-linked (same drive) or copied into the downloads folder under the
original archive name, where install.py picks them up as exact sources.

usage: python find_local.py ROOT [ROOT ...]
"""
import json
import os
import shutil
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

from wjlib import long_path, wj_hash_file

from paths import DOWNLOADS, STATE_DIR, WABBAJACK
SKIP_DIRS = {"$recycle.bin", "system volume information", "windows", "program files", "program files (x86)"}


def wanted(ml):
    manifest = json.loads((STATE_DIR / "downloads.json").read_text(encoding="utf-8")) if (STATE_DIR / "downloads.json").exists() else {}
    out = {}
    for a in ml["Archives"]:
        if a["State"]["$type"].startswith("GameFileSource"):
            continue
        m = manifest.get(a["Hash"], {})
        if m.get("ok") and m.get("hash") == a["Hash"]:
            continue
        if (DOWNLOADS / a["Name"]).exists():
            continue
        out[a["Hash"]] = a
    return out


def main(roots):
    with zipfile.ZipFile(WABBAJACK) as z:
        ml = json.loads(z.read("modlist"))
    targets = wanted(ml)
    by_size = defaultdict(list)
    for a in targets.values():
        by_size[a["Size"]].append(a)
    print(f"looking for {len(targets)} archives under {roots}", flush=True)
    found = {}
    downloads_real = os.path.realpath(DOWNLOADS).lower()
    for root in roots:
        for dirpath, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS
                       and not os.path.realpath(os.path.join(dirpath, d)).lower().startswith(downloads_real)]
            for fn in files:
                full = os.path.join(dirpath, fn)
                try:
                    size = os.path.getsize(long_path(full))
                except OSError:
                    continue
                cands = [a for a in by_size.get(size, []) if a["Hash"] not in found]
                if not cands:
                    continue
                h = wj_hash_file(full)
                for a in cands:
                    if a["Hash"] == h:
                        found[h] = full
                        dest = DOWNLOADS / a["Name"]
                        try:
                            os.link(long_path(full), long_path(dest))
                            how = "linked"
                        except OSError:
                            shutil.copyfile(long_path(full), long_path(dest))
                            how = "copied"
                        print(f"FOUND {a['Name']} <- {full} ({how})", flush=True)
    (STATE_DIR / "found_local.json").write_text(json.dumps(found, indent=1), encoding="utf-8")
    print(f"found {len(found)} of {len(targets)}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
