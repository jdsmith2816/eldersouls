"""For every native-plugin mod in upgrade_targets.json, find the files on its Nexus page
uploaded after the Anniversary Edition release (2021-11-11), download them, and classify
each SKSE DLL inside by the runtimes it declares (skse_audit.classify).

Writes upgrade_probe.json. Downloads go to upgrade_probe/ and are reused on rerun.
"""
import json
import os
import subprocess
import time
from pathlib import Path

import requests

from download import Nexus, fetch
from skse_audit import classify, support

from paths import SEVENZIP, STATE_DIR

WORK = STATE_DIR / "upgrade_probe"
AE_RELEASE = 1636588800  # 2021-11-11
GAME_IDS = {"SkyrimSpecialEdition": 1704, "Skyrim": 110}
MAX_FILES = int(os.environ.get("PROBE_MAX_FILES", "6"))
MAX_BYTES = 400_000_000


def gql(query):
    for attempt in range(5):
        r = requests.post("https://api.nexusmods.com/v2/graphql", json={"query": query}, timeout=60)
        if r.status_code == 200:
            return r.json()
        time.sleep(5 * (attempt + 1))
    r.raise_for_status()


def mod_info(game, mod):
    q = (f'{{ m: legacyModsByDomain(ids: [{{gameDomain: "{game.lower()}", modId: {mod}}}]) {{ nodes {{ name status version updatedAt }} }} '
         f'f: modFiles(modId: {mod}, gameId: {GAME_IDS[game]}) {{ fileId name version category date uri sizeInBytes }} }}')
    d = gql(q)["data"]
    nodes = (d.get("m") or {}).get("nodes") or [{}]
    return nodes[0], d.get("f") or []


def main():
    name = os.environ.get("PROBE_NAME", "upgrade")
    targets = json.loads((STATE_DIR / f"{name}_targets.json").read_text())
    out_path = STATE_DIR / f"{name}_probe.json"
    results = json.loads(out_path.read_text()) if out_path.exists() else {}
    nexus = Nexus()
    for mod, t in targets.items():
        if mod in results or not t["nexus"]:
            continue
        mod_id, game, file_id, _ = t["nexus"][0]
        page, files = mod_info(game, mod_id)
        cands = sorted((f for f in files if f["category"] != "REMOVED" and f["date"] >= AE_RELEASE
                        and int(f["sizeInBytes"] or 0) <= MAX_BYTES), key=lambda f: -f["date"])[:MAX_FILES]
        probed = []
        for f in cands:
            dest = WORK / str(mod_id) / f["uri"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                if not dest.exists():
                    fetch(nexus.link(game, mod_id, f["fileId"]), dest)
                ex = dest.with_suffix(dest.suffix + ".xp")
                if not ex.exists():
                    subprocess.run([SEVENZIP, "x", "-y", "-bso0", "-bsp0", f"-o{ex}", str(dest), "*.dll", "-r"], capture_output=True)
                dlls = []
                for p in sorted(ex.rglob("*.dll")) if ex.exists() else []:
                    info = classify(str(p))
                    if info:
                        dlls.append({"dll": str(p.relative_to(ex)), "supports": support(info), **info})
                probed.append({"file_id": f["fileId"], "name": f["name"], "version": f["version"], "category": f["category"],
                               "date": f["date"], "dlls": dlls})
            except Exception as e:
                probed.append({"file_id": f["fileId"], "name": f["name"], "error": str(e)[:200]})
        results[mod] = {"mod_id": mod_id, "page": page, "files_after_ae": len([f for f in files if f["date"] >= AE_RELEASE]),
                        "live_files": len([f for f in files if f["category"] != "REMOVED"]), "probed": probed}
        out_path.write_text(json.dumps(results, indent=1))
        stops = ("1.6.640", "1.6.1170", "1.7.104")
        best = {k: any(d["supports"][k] for p in probed for d in p.get("dlls", [])) for k in stops}
        print(f"{mod[:40]:40} status={page.get('status')} post-AE files={results[mod]['files_after_ae']} "
              + " ".join(f"{k}={best[k]}" for k in stops), flush=True)


if __name__ == "__main__":
    main()
