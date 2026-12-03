"""Availability audit for a Wabbajack 2.x modlist whose downloads folder is lost.

For every archive the list needs, decide where it can come from today:
  exact       the original file is still served (Nexus non-REMOVED, or URL answers)
  substitute  the original Nexus file is gone; another file of the same mod is chosen
  missing     nothing automatic; needs a manual source or replacement
  game        comes from the local Skyrim SE install

Writes audit.json (full detail, consumed by download.py / install.py) and audit.csv.
No downloads happen here.
"""
import csv
import json
import re
import sys
import time
import zipfile
from pathlib import Path

import requests

from paths import STATE_DIR, WABBAJACK
GAME_IDS = {"SkyrimSpecialEdition": 1704, "Skyrim": 110}
GAME_DOMAINS = {"SkyrimSpecialEdition": "skyrimspecialedition", "Skyrim": "skyrim"}
GRAPHQL = "https://api.nexusmods.com/v2/graphql"
BATCH = 15
CDN_REMAP = {
    "wabbajack.b-cdn.net": "authored-files.wabbajack.org",
    "wabbajack-mirror.b-cdn.net": "mirror.wabbajack.org",
}


def load_modlist():
    with zipfile.ZipFile(WABBAJACK) as z:
        return json.loads(z.read("modlist"))


def stem(name):
    """File display name without version-looking tokens, for same-file matching across versions."""
    s = name.lower()
    s = re.sub(r"\b(\d{1,2})k\b", lambda m: f" res{chr(ord('a') + int(m.group(1)))} ", s)
    s = re.sub(r"\bv?\d+(?:[._-]\d+)*[a-z]?\b", " ", s)
    s = re.sub(r"[^a-z]+", " ", s)
    return " ".join(s.split())


def fetch_mod_files(keys):
    """keys: list of (game, mod_id). Returns {(game, mod_id): [file, ...] or None}."""
    out = {}
    for i in range(0, len(keys), BATCH):
        chunk = keys[i:i + BATCH]
        parts = [
            f'm{j}: modFiles(modId: {mod}, gameId: {GAME_IDS[game]}) '
            "{ fileId name version category date uri sizeInBytes }"
            for j, (game, mod) in enumerate(chunk)
        ]
        query = "{ " + " ".join(parts) + " }"
        for attempt in range(5):
            r = requests.post(GRAPHQL, json={"query": query}, timeout=60)
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(5 * (attempt + 1))
                continue
            r.raise_for_status()
            break
        body = r.json()
        data = body.get("data") or {}
        for j, key in enumerate(chunk):
            out[key] = data.get(f"m{j}")
        print(f"  nexus {min(i + BATCH, len(keys))}/{len(keys)}", file=sys.stderr)
        time.sleep(0.4)
    return out


def choose_substitute(orig, files, wj_name):
    live = [f for f in files if f["category"] != "REMOVED"]
    if not live:
        return None, "no live files on mod page"
    ref_name = orig["name"] if orig else wj_name
    ref_date = orig["date"] if orig else 0
    ref_stem = stem(ref_name)
    same = [f for f in live if stem(f["name"]) == ref_stem]
    newer = sorted((f for f in same if f["date"] >= ref_date), key=lambda f: f["date"])
    if newer:
        return newer[0], "closest newer file with the same name"
    if same:
        return max(same, key=lambda f: f["date"]), "latest file with the same name (all are older)"
    if orig and orig["category"] not in ("MAIN", "REMOVED"):
        return None, f"original was a {orig['category']} file with no same-name successor"
    mains = [f for f in live if f["category"] == "MAIN"]
    if mains:
        return max(mains, key=lambda f: f["date"]), "latest MAIN file (name changed; verify)"
    return None, "no same-name or MAIN file"


def probe_url(url):
    try:
        r = requests.head(url, allow_redirects=True, timeout=30)
        if r.status_code in (403, 405):
            r = requests.get(url, stream=True, allow_redirects=True, timeout=30)
            r.close()
        return r.status_code
    except requests.RequestException as e:
        return f"error: {type(e).__name__}"


def cdn_url(url):
    for old, new in CDN_REMAP.items():
        url = url.replace(old, new)
    return url.replace(" ", "%20")


def main():
    ml = load_modlist()
    archives = ml["Archives"]
    nexus_keys = sorted({
        (a["State"]["GameName"], a["State"]["ModID"])
        for a in archives if a["State"]["$type"].startswith("NexusDownloader")
    })
    print(f"querying {len(nexus_keys)} Nexus mods", file=sys.stderr)
    mod_files = fetch_mod_files(nexus_keys)

    rows = []
    for a in archives:
        st = a["State"]
        kind = st["$type"].split(",")[0].replace("+State", "")
        row = {"hash": a["Hash"], "name": a["Name"], "size": a["Size"], "source": kind,
               "status": None, "note": "", "url": None, "sub": None}
        if kind == "NexusDownloader":
            game, mod, fid = st["GameName"], st["ModID"], st["FileID"]
            row.update(game=game, mod_id=mod, file_id=fid, mod_name=st.get("Name"))
            files = mod_files.get((game, mod))
            page = f"https://www.nexusmods.com/{GAME_DOMAINS[game]}/mods/{mod}"
            row["url"] = f"{page}?tab=files&file_id={fid}"
            if files is None:
                row.update(status="missing", note="mod page hidden or deleted")
            else:
                orig = next((f for f in files if f["fileId"] == fid), None)
                if orig and orig["category"] != "REMOVED":
                    row.update(status="exact", note=orig["category"])
                else:
                    sub, why = choose_substitute(orig, files, a["Name"])
                    if sub:
                        row.update(status="substitute", note=why, sub={
                            "file_id": sub["fileId"], "name": sub["name"], "version": sub["version"],
                            "file_name": sub["uri"], "size": int(sub["sizeInBytes"] or 0),
                            "category": sub["category"],
                            "url": f"{page}?tab=files&file_id={sub['fileId']}",
                        })
                    else:
                        row.update(status="missing", note=why)
                    if orig:
                        row["orig_version"] = orig["version"]
        elif kind == "GameFileSourceDownloader":
            row.update(status="game", note=st["GameFile"], url=st["GameFile"])
        elif kind == "WabbajackCDNDownloader":
            url = cdn_url(st["Url"])
            code = probe_url(url + "/definition.json.gz")
            row.update(url=url, status="exact" if code == 200 else "missing", note=f"CDN {code}")
        elif kind == "HttpDownloader":
            code = probe_url(st["Url"])
            row.update(url=st["Url"], status="exact" if code == 200 else "missing", note=f"HTTP {code}")
        elif kind == "ModDBDownloader":
            code = probe_url(st["Url"])
            row.update(url=st["Url"], status="manual", note=f"ModDB page {code}; download by hand")
        else:
            url = st.get("Url") or st.get("URL")
            row.update(url=url, status="manual", note=f"{kind}: download by hand")
        rows.append(row)

    (STATE_DIR / "audit.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    with open(STATE_DIR / "audit.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["status", "source", "name", "size_mb", "note", "url", "sub_name", "sub_version", "sub_url"])
        for r in sorted(rows, key=lambda r: (r["status"], r["name"].lower())):
            s = r["sub"] or {}
            w.writerow([r["status"], r["source"], r["name"], round(r["size"] / 1e6, 1), r["note"], r["url"],
                        s.get("name"), s.get("version"), s.get("url")])

    from collections import Counter
    c = Counter(r["status"] for r in rows)
    gb = Counter()
    for r in rows:
        gb[r["status"]] += r["size"]
    for k in sorted(c):
        print(f"{k:11} {c[k]:5}  {gb[k] / 1e9:7.1f} GB (original sizes)")


if __name__ == "__main__":
    main()
