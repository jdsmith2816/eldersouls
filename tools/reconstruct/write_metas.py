"""Write the Wabbajack 4 / MO2 .meta of every archive in MO2\\downloads that lacks a valid one, and link mod
folders to their archives.

An archive's source comes from the original 1.5.3 list, matched by WJ xxHash64:
  exact       the archive is a 1.5.3 archive; its State becomes the .meta
  recorded    download.py fetched it in place of a 1.5.3 archive (downloads.json records the file and its hash):
              the audit's substitute Nexus file, or the 1.5.3 URL whose content has changed since
Anything else (Classic additions without a .meta, overrides.json substitutions) is reported, never guessed.
A .meta that already resolves under Wabbajack 4 is never touched.

Mod meta.ini: an installationFile that names nothing in downloads is repointed only when it names a 1.5.3
archive whose hash one file in downloads holds (see fix_links).

Hashes are cached in .scratch\\reconstruct\\hash_cache.json (key "path|size|mtime_ns", shared with install.py).
Report: .scratch\\download_metas.md. Validate afterwards: python tools\\reconstruct\\check_wj_meta.py

Usage: python tools\\reconstruct\\write_metas.py   (MO2 closed)
"""
import json
import re
import subprocess
import sys
import unicodedata
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from check_wj_meta import archives, check_meta, mod_links, qt_unquote, resolve
from paths import DATA, MO2, ROOT, STATE_DIR, WABBAJACK
from wjlib import wj_hash_file

HASH_CACHE = STATE_DIR / "hash_cache.json"
REPORT = ROOT / ".scratch" / "download_metas.md"
# Original GameName -> (MO2 gameName, Nexus domain). MO2 game short names; Wabbajack maps them through
# GameRegistry.GetByMO2ArchiveName ("skyrimse", "skyrim"; case-insensitive).
GAMES = {"SkyrimSpecialEdition": ("SkyrimSE", "skyrimspecialedition"), "Skyrim": ("Skyrim", "skyrim")}
MO2_TAIL = ["installed=true", "uninstalled=false", "removed=false"]
MANUAL_KINDS = {"Mega", "ModDB", "MediaFire", "GoogleDrive", "LoversLab", "Manual"}


def value(v):
    """A QSettings-readable, ASCII-only ini value: display text is folded to ASCII, and a value QSettings
    would split or misread (commas, semicolons, quotes, backslashes, edge spaces) is quoted and escaped."""
    v = unicodedata.normalize("NFKD", str(v)).encode("ascii", "ignore").decode()
    if re.search(r'[,;"\\]', v) or v != v.strip():
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return v


def meta_lines(archive, sub):
    """[General] lines for a 1.5.3 archive; sub is the audit's substitute Nexus file, if one was downloaded."""
    st = archive["State"]
    t = st["$type"].split(",")[0].split("+")[0]
    if t == "NexusDownloader":
        game, domain = GAMES[st["GameName"]]
        name, version = (sub["name"], sub["version"]) if sub else (st.get("Name"), st.get("Version"))
        lines = [f"gameName={game}", f"modID={st['ModID']}", f"fileID={sub['file_id'] if sub else st['FileID']}",
                 f"url={value(f'https://www.nexusmods.com/{domain}/mods/{st['ModID']}')}"]
        lines += [f"name={value(name.strip())}"] if name and name.strip() else []
        lines += [f"version={value(version)}"] if version and version != "0.0.0.0" else []
        return lines + MO2_TAIL
    if t == "GoogleDriveDownloader":
        lines = [f"directURL=https://drive.google.com/uc?id={st['Id']}&export=download"]
    elif t in ("HttpDownloader", "WabbajackCDNDownloader", "MegaDownloader", "MediaFireDownloader", "ModDBDownloader"):
        lines = [f"directURL={value(st['Url'])}"]
        if st.get("Headers"):
            lines.append(f"directURLHeaders={value('|'.join(st['Headers']))}")
    elif t == "LoversLabDownloader":  # Wabbajack 4 cannot download from LoversLab; the user fetches it
        page = st["URL"].replace("http://", "https://", 1)
        lines = [f"manualURL={value(page)}", f"prompt={value('Download ' + archive['Name'] + ' from this page')}"]
    elif t == "GameFileSourceDownloader":
        lines = [f"gameName={st['Game']}", f"gameFile={st['GameFile']}"]
        return lines + MO2_TAIL
    else:
        raise KeyError(f"no Wabbajack 4 .meta form for source {t}")
    return ["gameName=SkyrimSE"] + lines + MO2_TAIL


def hash_all(files):
    cache = json.loads(HASH_CACHE.read_text()) if HASH_CACHE.exists() else {}
    keys = {f: f"{f}|{f.stat().st_size}|{f.stat().st_mtime_ns}" for f in files}
    todo = [f for f, k in keys.items() if k not in cache]
    print(f"hashing {len(todo)} of {len(files)} archives", flush=True)
    with ThreadPoolExecutor(4) as pool:
        for f, h in zip(todo, pool.map(wj_hash_file, todo)):
            cache[keys[f]] = h
    if todo:
        HASH_CACHE.write_text(json.dumps(cache))
    return {f: cache[k] for f, k in keys.items()}


def set_installation_file(ini_path, name):
    text = ini_path.read_bytes().decode("utf-8", "surrogateescape")
    text = re.sub(r"^installationFile=[^\r\n]*", lambda m: f"installationFile={value(name)}", text, count=1, flags=re.M)
    ini_path.write_bytes(text.encode("utf-8", "surrogateescape"))


def main():
    if "ModOrganizer.exe" in subprocess.run(["tasklist"], capture_output=True, text=True).stdout:
        sys.exit("ModOrganizer.exe is running; close MO2 first")
    with zipfile.ZipFile(WABBAJACK) as z:
        ml = json.loads(z.read("modlist"))
        orig_inst = {d["To"].split("\\")[1]: installation_file(z.read(d["SourceDataID"])) for d in ml["Directives"]
                     if d["$type"].startswith("InlineFile") and re.fullmatch(r"mods\\[^\\]+\\meta\.ini", d["To"])}
    by_hash = {a["Hash"]: a for a in ml["Archives"]}
    by_name = {a["Name"]: a for a in ml["Archives"]}
    manifest = json.loads((STATE_DIR / "downloads.json").read_text(encoding="utf-8"))
    audit = {a["hash"]: a for a in json.loads((STATE_DIR / "audit.json").read_text(encoding="utf-8"))}
    overrides = json.loads((DATA / "overrides.json").read_text(encoding="utf-8"))
    recorded = {(m["file"], m["hash"]): h for h, m in manifest.items() if m.get("ok") and m["hash"] != h}
    unavailable = {h: m["error"] for h, m in manifest.items() if not m.get("ok")}

    files = archives()
    hashes = hash_all(files)
    rows = []  # one per archive: file, hash, status, kind, detail, orig (1.5.3 archive or None), origin, reason
    written = 0
    for f in files:
        h = hashes[f]
        meta = f.with_name(f.name + ".meta")
        kind, detail = check_meta(meta)
        orig, origin = (by_hash[h], "exact") if h in by_hash else (None, None)
        if not orig and (f.name, h) in recorded:
            orig, origin = by_hash[recorded[f.name, h]], "recorded"
        row = {"file": f.name, "hash": h, "orig": orig, "origin": origin}
        lines, why = None, None
        if orig:
            nexus = orig["State"]["$type"].startswith("NexusDownloader")
            sub = audit.get(orig["Hash"], {}).get("sub") if origin == "recorded" and nexus else None
            row["sub"] = sub
            if origin == "recorded" and nexus and not sub:
                why = f"recorded download for 1.5.3 {orig['Name']} has no audit substitute file"
            else:
                try:
                    lines = meta_lines(orig, sub)
                except KeyError as e:
                    why = str(e)
        else:
            sub_for = [o for o, s in overrides.items() if s == f.name]
            why = (f"overrides.json substitution for 1.5.3 {sub_for[0]}; no recorded source" if sub_for
                   else "matches no 1.5.3 archive by hash")
        expected = resolve(dict(l.split("=", 1) for l in lines)) if lines else None
        if kind:
            # A valid .meta is never rewritten; one that names another source than the 1.5.3 archive is the
            # author's own (Classic additions, updates), and audit.json says nothing about it.
            rows.append(row | {"status": "kept", "kind": kind, "detail": detail,
                               "origin": origin if expected == (kind, detail) else None})
        elif lines:
            meta.write_bytes(("[General]\r\n" + "\r\n".join(lines) + "\r\n").encode("ascii"))
            written += 1
            rows.append(row | {"status": "written", "kind": expected[0], "detail": expected[1]})
        else:
            rows.append(row | {"status": "unmatched", "kind": None, "reason": f"{why} ({detail})"})

    # Where each 1.5.3-sourced .meta stands today, per audit.json (and download.py's failures).
    for r in rows:
        r["blocker"] = r["risk"] = r["manual"] = None
        if r["status"] == "unmatched" or not r["origin"]:
            continue
        o, a = r["orig"], audit.get(r["orig"]["Hash"], {})
        if r["kind"] == "Nexus":
            if o["Hash"] in unavailable:
                r["blocker"] = ("Nexus mod hidden or removed", unavailable[o["Hash"]].split("download_link ")[-1])
            elif r["origin"] == "exact" and a.get("status") == "substitute":
                r["blocker"] = ("Nexus file removed", f"audit picked file {a['sub']['file_id']} instead")
            elif (r["sub"] or {}).get("category", a.get("note")) == "ARCHIVED":
                r["risk"] = "Nexus file archived (still served through the API)"
        elif r["kind"] in ("Http", "WabbajackCDN"):
            if a.get("status") == "missing":
                cause = "Wabbajack CDN file gone" if r["kind"] == "WabbajackCDN" else "Direct URL dead"
                r["blocker"] = (cause, f"{a['note']}: {a.get('url', '')}")
            elif r["origin"] == "recorded":
                r["risk"] = f"URL content changed since 1.5.3 ({r['detail']})"
        if r["kind"] in MANUAL_KINDS:
            r["manual"] = f"{r['kind']}: {r['detail']}"

    local = defaultdict(set)  # 1.5.3 archive hash -> files in downloads holding it, or download.py's stand-in
    for f in files:
        local[hashes[f]].add(f.name)
    file_hash = {f.name: hashes[f] for f in files}
    for h, m in manifest.items():
        if m.get("ok") and file_hash.get(m["file"]) == m["hash"]:
            local[h].add(m["file"])
    links = fix_links({f.name for f in files}, local, by_name, orig_inst)
    absent = [a for a in ml["Archives"] if not local.get(a["Hash"])]
    write_report(rows, links, absent, audit)
    print(f"archives {len(rows)}: .meta written this run {written}, unmatched "
          f"{sum(1 for r in rows if r['status'] == 'unmatched')}; blockers {sum(1 for r in rows if r['blocker'])}; "
          f"meta.ini repointed this run {links['fixed']}, unresolved {len(links['unresolved'])}; report {REPORT}")


def installation_file(ini_bytes):
    m = re.search(rb"^installationFile=([^\r\n]*)", ini_bytes, re.M)
    return qt_unquote(m.group(1).decode("utf-8", "replace").strip()) if m else ""


def fix_links(names, local, by_name, orig_inst):
    """Repoint an installationFile that names a 1.5.3 archive (by file name, or a path ending in one) to the one
    file in downloads holding that archive's hash, or download.py's recorded stand-in for it. Wabbajack sources
    each file from any archive holding identical bytes, so the 1.5.3 directives do not say which archive a mod
    was installed from; a name that is not a 1.5.3 archive, or an empty one, is reported, not guessed."""
    ini_links, no_ini = mod_links(names)
    fixed, unresolved, unlinked = 0, [], []
    for mod, (inst, problem) in ini_links.items():
        if inst in names:
            continue
        if not inst and not problem:
            unlinked.append(mod)
            continue
        named = by_name.get(re.split(r"[\\/]", inst)[-1]) if inst else None
        targets = local.get(named["Hash"], set()) if named else set()
        if problem and problem.startswith("meta.ini parse error"):
            unresolved.append((mod, inst, problem))
        elif len(targets) == 1:
            target = next(iter(targets))
            set_installation_file(MO2 / "mods" / mod / "meta.ini", target)
            ini_links[mod] = (target, None)
            fixed += 1
        elif not named:
            unresolved.append((mod, inst, "not a 1.5.3 archive name"))
        elif not targets:
            unresolved.append((mod, inst, "1.5.3 archive not in downloads"))
        else:
            unresolved.append((mod, inst, "1.5.3 archive held by " + "; ".join(sorted(targets))))
    # Every link that differs from the 1.5.3 meta.ini, so a rerun reports what earlier runs changed.
    repointed = [(m, orig_inst[m], inst) for m, (inst, _) in ini_links.items()
                 if m in orig_inst and inst and inst != orig_inst[m] and inst in names]
    return {"fixed": fixed, "repointed": repointed, "unresolved": unresolved, "unlinked": unlinked,
            "no_ini": no_ini, "checked": len(ini_links)}


def write_report(rows, links, absent, audit):
    audit_time = datetime.fromtimestamp((STATE_DIR / "audit.json").stat().st_mtime).strftime("%Y-%m-%d")
    w = [r for r in rows if r["status"] != "unmatched"]
    out = ["# Download metas", "",
           "Generated by `python tools\\reconstruct\\write_metas.py`; validate with "
           "`python tools\\reconstruct\\check_wj_meta.py`. Source availability is from `audit.json` "
           f"({audit_time}) and download.py's failures in `downloads.json`.", "",
           "## Counts", "", "| Source the .meta resolves to | Archives |", "|---|---|"]
    labels = {"exact": "", "recorded": " (download.py's stand-in for a 1.5.3 archive)",
              None: " (own .meta, not from 1.5.3)"}
    for (kind, origin), n in sorted(Counter((r["kind"], r["origin"]) for r in w).items(), key=str):
        out.append(f"| {kind}{labels[origin]} | {n} |")
    out.append(f"| no valid .meta | {len(rows) - len(w)} |")
    out.append(f"| total | {len(rows)} |")

    out += ["", "## Archives with no match", "",
            "These have no valid `.meta`; Wabbajack ignores them until one is written by hand.", ""]
    um = [r for r in rows if r["status"] == "unmatched"]
    out += [f"- `{r['file']}`: {r['reason']}" for r in um] or ["None."]

    out += ["", "## Wabbajack-phase blockers", "",
            "Metas whose source does not serve the file today. A Wabbajack 4 install cannot fetch these.", ""]
    by_cause = defaultdict(list)
    for r in w:
        if r["blocker"]:
            by_cause[r["blocker"][0]].append(r)
    for cause, rs in sorted(by_cause.items()):
        out += [f"### {cause} ({len(rs)})", ""]
        out += [f"- `{r['file']}`: {r['blocker'][1]}" for r in sorted(rs, key=lambda r: r["file"].lower())]
        out.append("")
    if not by_cause:
        out += ["None.", ""]

    out += ["## Manual downloads", "",
            "Wabbajack 4 hands these sources to the user to download in a browser; they are not dead.", ""]
    out += [f"- `{r['file']}`: {r['manual']}" for r in w if r["manual"]] or ["None."]

    risks = [r for r in w if r["risk"]]
    out += ["", f"## At risk ({len(risks)})", "",
            "Served today, but a source Nexus or the host may drop or change. download.py fetched every archived "
            "Nexus file below through the API.", ""]
    for cause, n in sorted(Counter(r["risk"].split(" (")[0] if "URL" in r["risk"] else r["risk"]
                                   for r in risks).items()):
        out.append(f"- {cause}: {n}")
    out += [f"- `{r['file']}`: {r['risk']}" for r in risks if "URL" in r["risk"]]

    out += ["", f"## 1.5.3 archives not in downloads ({len(absent)})", "",
            "No file in downloads holds these hashes, so they have no `.meta`.", ""]
    out += [f"- `{a['Name']}`: {a['State']['$type'].split(',')[0].split('+')[0]}, "
            f"{audit.get(a['Hash'], {}).get('status', '?')} ({audit.get(a['Hash'], {}).get('note', '')})"
            for a in sorted(absent, key=lambda a: a["Name"].lower())]

    out += ["", "## Mod links (meta.ini installationFile)", "",
            f"Checked {links['checked']} mod folders with a meta.ini (separators skipped); "
            f"{len(links['no_ini'])} folders have no meta.ini.", "",
            f"- Differs from the 1.5.3 meta.ini, repointed by hash: {len(links['repointed'])}",
            f"- Names a file not in downloads, left unresolved: {len(links['unresolved'])}",
            f"- Empty, as in 1.5.3 (made by hand or by a tool; left unlinked): {len(links['unlinked'])}", ""]
    if links["repointed"]:
        out += ["### Repointed", ""] + [f"- `{m}`: `{old}` -> `{new}`" for m, old, new in links["repointed"]] + [""]
    if links["unresolved"]:
        out += ["### Unresolved", ""] + [f"- `{m}`: `{old}`: {why}" for m, old, why in links["unresolved"]] + [""]
    if links["unlinked"]:
        out += ["### Unlinked", "", "; ".join(f"`{m}`" for m in links["unlinked"]), ""]
    if links["no_ini"]:
        out += ["### No meta.ini", "", "; ".join(f"`{m}`" for m in links["no_ini"]), ""]
    REPORT.write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
