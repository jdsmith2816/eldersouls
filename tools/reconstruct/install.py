"""Best-effort installer for a Wabbajack 2.x modlist when some archives are missing or
replaced by other versions.

Wabbajack refuses to install unless every archive matches byte for byte. This script
replays the list's directives with whatever archives exist and records every deviation:

  FromArchive          copy the file; exact if its hash matches, else "changed"
  PatchedFromArchive   apply the Octodiff patch only if the source hash matches;
                       otherwise install the unpatched source and mark "patch_skipped"
  InlineFile           written from the .wabbajack (always exact)
  RemappedInlineFile   inline file with game/MO2/download path placeholders filled in
  CreateBSA            pack the staged TEMP_BSA_FILES/<id> folder into the BSA. Staged files
                       live in BSA_STAGING and are kept, so a BSA can be rebuilt whole when
                       only one of the archives feeding it is reinstalled
  MergedPatch          zEdit merge: concatenated sources + patch; a changed source is
                       zero-filled and the output kept only if its hash matches

Archive sources, in priority order:
  1. overrides.json  {"<original archive name>": "<file name in downloads>"}  (your picks)
  2. downloads.json  (download.py results: exact or substitute)
  3. any other file in the downloads folder whose hash equals an original archive hash
  4. game files from the Skyrim install

Resumable: finished archives are recorded in install_state.json.
Reports: REPORTS (summary.md, files.csv, archives.csv).

usage: python install.py [--workers N] [--only-report]
"""
import argparse
import csv
import io
import json
import os
import shutil
import subprocess
import threading
import time
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from wjlib import BsaReader, long_path, octodiff_apply, wj_hash_bytes, wj_hash_file, write_bsa

from paths import DATA, DOWNLOADS, GAME, MO2 as OUT, REPORTS, SEVENZIP, STATE_DIR, WABBAJACK, require_original

TMP = STATE_DIR / "tmp"
BSA_STAGING = STATE_DIR / "bsa_staging"
STATE_FILE = STATE_DIR / "install_state.json"
HASH_CACHE = STATE_DIR / "hash_cache.json"
lock = threading.Lock()


def placeholders():
    out = {}
    for key, path in (("GAME_PATH", GAME), ("MO2_PATH", OUT), ("DOWNLOAD_PATH", DOWNLOADS)):
        back = str(path).replace("/", "\\")
        out[f"{{--||{key}_MAGIC_BACK||--}}"] = back
        out[f"{{--||{key}_MAGIC_DOUBLE_BACK||--}}"] = back.replace("\\", "\\\\")
        out[f"{{--||{key}_MAGIC_FORWARD||--}}"] = back.replace("\\", "/")
    return out


def out_path(rel):
    head, _, rest = rel.partition("\\")
    return BSA_STAGING / rest if head.lower() == "temp_bsa_files" else OUT / rel


def write_bytes(rel, data):
    dest = out_path(rel)
    os.makedirs(long_path(dest.parent), exist_ok=True)
    with open(long_path(dest), "wb") as f:
        f.write(data)


def mod_of(rel):
    parts = rel.split("\\")
    return f"mods\\{parts[1]}" if parts[0].lower() == "mods" and len(parts) > 2 else parts[0]


class Index:
    """Case-insensitive lookup of files in an extracted folder, with suffix fallback for
    substitute archives whose top-level folders were renamed between versions."""

    def __init__(self, root):
        self.root = root
        self.exact = {}
        self.suffix = defaultdict(list)
        for dirpath, _, files in os.walk(long_path(root)):
            for fn in files:
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, long_path(root)).lower()
                self.exact[rel] = full
                parts = rel.split("\\")
                for k in range(1, len(parts) + 1):
                    self.suffix["\\".join(parts[-k:])].append(full)

    def find(self, rel, fuzzy):
        rel = rel.lower().replace("/", "\\")
        if rel in self.exact:
            return self.exact[rel], False
        if not fuzzy:
            return None, False
        parts = rel.split("\\")
        for k in range(len(parts), 0, -1):
            hits = self.suffix.get("\\".join(parts[-k:]), [])
            if len(hits) == 1:
                return hits[0], True
        return None, False


def extract(archive, dest):
    os.makedirs(dest, exist_ok=True)
    p = subprocess.run([str(SEVENZIP), "x", "-y", "-bso0", "-bsp0", f"-o{dest}", str(archive)],
                       capture_output=True, text=True, errors="replace")
    return p.returncode, p.stderr.strip()[-300:]


def resolve_sources(ml):
    """original archive hash -> {"path", "exact", "how"}"""
    by_hash = {a["Hash"]: a for a in ml["Archives"]}
    by_name = {a["Name"]: a for a in ml["Archives"]}
    sources = {}
    manifest = json.loads((STATE_DIR / "downloads.json").read_text(encoding="utf-8")) if (STATE_DIR / "downloads.json").exists() else {}
    for h, m in manifest.items():
        if m.get("ok") and (DOWNLOADS / m["file"]).exists():
            exact = m["hash"] == h
            sources[h] = {"path": DOWNLOADS / m["file"], "exact": exact, "how": "download" if exact else "substitute"}
    overrides_path = DATA / "overrides.json"
    if overrides_path.exists():
        for name, fname in json.loads(overrides_path.read_text(encoding="utf-8")).items():
            a = by_name.get(name)
            if a and (DOWNLOADS / fname).exists():
                sources[a["Hash"]] = {"path": DOWNLOADS / fname, "exact": False, "how": "override"}
    cache = json.loads(HASH_CACHE.read_text()) if HASH_CACHE.exists() else {}
    known = {str(s["path"]) for s in sources.values()}
    for f in DOWNLOADS.iterdir():
        if not f.is_file() or f.suffix in (".meta", ".part") or str(f) in known:
            continue
        key = f"{f}|{f.stat().st_size}|{f.stat().st_mtime_ns}"
        if key not in cache:
            cache[key] = wj_hash_file(f)
        h = cache[key]
        if h in by_hash and (h not in sources or not sources[h]["exact"]):
            sources[h] = {"path": f, "exact": True, "how": "found in downloads"}
    for a in ml["Archives"]:
        st = a["State"]
        if st["$type"].startswith("GameFileSource"):
            p = GAME / st["GameFile"]
            if p.exists():
                key = f"{p}|{p.stat().st_size}|{p.stat().st_mtime_ns}"
                if key not in cache:
                    cache[key] = wj_hash_file(p)
                sources[a["Hash"]] = {"path": p, "exact": cache[key] == a["Hash"], "how": "game file"}
    HASH_CACHE.write_text(json.dumps(cache))
    return sources


def install_archive(zf, archive, src, directives):
    rows = []
    work = TMP / archive["Hash"].replace("/", "_").replace("+", "-").rstrip("=")
    shutil.rmtree(long_path(work), ignore_errors=True)
    path = src["path"]
    fuzzy = not src["exact"]
    ext = path.suffix.lower()
    bsa = None
    index = None
    note = ""
    nested = {}
    try:
        if ext == ".bsa":
            bsa = BsaReader(path)
        elif ext not in (".esm", ".esp", ".esl"):
            rc, err = extract(path, work)
            if rc != 0:
                note = f"7z exit {rc}: {err}"
            index = Index(work)
        def open_source(hp):
            """ArchiveHashPath -> (bytes-or-path, matched_fuzzily) or (None, False)."""
            if len(hp) == 1:
                return str(path), False
            if bsa is not None:
                try:
                    return bsa.read(hp[1]), False
                except KeyError:
                    return None, False
            p, fz = index.find(hp[1], fuzzy)
            if p is None or len(hp) == 2:
                return p, fz
            if p not in nested:
                if p.lower().endswith(".bsa"):
                    nested[p] = BsaReader(p)
                else:
                    sub = work.parent / (work.name + f"_n{len(nested)}")
                    extract(p, sub)
                    nested[p] = Index(sub)
            inner = nested[p]
            if isinstance(inner, BsaReader):
                try:
                    return inner.read(hp[2]), fz
                except KeyError:
                    return None, fz
            q, fz2 = inner.find(hp[2], fuzzy)
            return q, fz or fz2

        for d in directives:
            kind = d["$type"].split(",")[0]
            hp = d["ArchiveHashPath"]
            data, moved = open_source(hp)
            row = {"to": d["To"], "kind": kind, "archive": archive["Name"], "source": hp[-1], "status": None, "detail": ""}
            if data is None:
                row["status"] = "missing_in_archive"
                rows.append(row)
                continue
            if moved:
                row["detail"] = "matched by path suffix"
            raw = data if isinstance(data, bytes) else None
            src_hash = wj_hash_bytes(raw) if raw is not None else wj_hash_file(data)
            dest = out_path(d["To"])
            os.makedirs(long_path(dest.parent), exist_ok=True)
            if kind == "PatchedFromArchive" and src_hash == d["FromHash"]:
                basis = io.BytesIO(raw) if raw is not None else open(long_path(data), "rb")
                with basis, open(long_path(dest), "wb") as out:
                    octodiff_apply(basis, zf.read(d["PatchID"]), out)
                row["status"] = "patched" if wj_hash_file(dest) == d["Hash"] else "patch_output_mismatch"
            else:
                if raw is not None:
                    with open(long_path(dest), "wb") as f:
                        f.write(raw)
                else:
                    shutil.copyfile(long_path(data), long_path(dest))
                if kind == "FromArchive":
                    row["status"] = "exact" if src_hash == d["Hash"] else "changed"
                else:
                    row["status"] = "patch_skipped"
                    row["detail"] = (row["detail"] + "; " if row["detail"] else "") + "source differs from what the patch expects; unpatched file installed"
            rows.append(row)
    finally:
        if bsa:
            bsa.close()
        for v in nested.values():
            if isinstance(v, BsaReader):
                v.close()
        for p in TMP.glob(work.name + "*"):
            shutil.rmtree(long_path(p), ignore_errors=True)
    return rows, note


def main():
    require_original()
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--only-report", action="store_true")
    args = ap.parse_args()
    zf = zipfile.ZipFile(WABBAJACK)
    ml = json.loads(zf.read("modlist"))
    archives = {a["Hash"]: a for a in ml["Archives"]}
    state = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {"archives": {}, "inline": False, "bsa": {}, "merged": {}}
    os.makedirs(long_path(OUT), exist_ok=True)
    TMP.mkdir(exist_ok=True)

    def save():
        STATE_FILE.write_text(json.dumps(state), encoding="utf-8")

    by_archive = defaultdict(list)
    inline, bsas, merged = [], [], []
    for d in ml["Directives"]:
        k = d["$type"].split(",")[0]
        if k in ("FromArchive", "PatchedFromArchive"):
            by_archive[d["ArchiveHashPath"][0]].append(d)
        elif k in ("InlineFile", "RemappedInlineFile"):
            inline.append(d)
        elif k == "CreateBSA":
            bsas.append(d)
        elif k == "MergedPatch":
            merged.append(d)

    if not args.only_report:
        print("resolving archive sources", flush=True)
        sources = resolve_sources(ml)
        state["sources"] = {h: {**s, "path": str(s["path"])} for h, s in sources.items()}
        save()

        paths_key = f"{OUT}|{GAME}|{DOWNLOADS}"
        if state["inline"] != paths_key:
            # First run writes every inline file; after a path change only the
            # path-bearing (remapped) ones are rewritten, so MO2 edits to profiles survive.
            todo = inline if state["inline"] is False else [d for d in inline if d["$type"].startswith("Remapped")]
            ph = placeholders()
            for d in todo:
                data = zf.read(d["SourceDataID"])
                if d["$type"].startswith("Remapped"):
                    text = data.decode("utf-8")
                    for k, v in ph.items():
                        text = text.replace(k, v)
                    data = text.encode("utf-8")
                write_bytes(d["To"], data)
            state["inline"] = paths_key
            save()
            print(f"inline files written: {len(todo)}", flush=True)

        pending = [h for h in by_archive if h not in state["archives"] or state["archives"][h].get("source") != state["sources"].get(h, {}).get("path")]
        pending.sort(key=lambda h: archives[h]["Size"])
        print(f"{len(pending)} archives to install", flush=True)

        def work(h):
            a = archives[h]
            src = sources.get(h)
            if not src:
                rows = [{"to": d["To"], "kind": d["$type"].split(",")[0], "archive": a["Name"], "source": d["ArchiveHashPath"][-1],
                         "status": "archive_unavailable", "detail": ""} for d in by_archive[h]]
                return h, rows, "no source", None
            zlocal = zipfile.ZipFile(WABBAJACK)
            try:
                rows, note = install_archive(zlocal, a, src, by_archive[h])
            finally:
                zlocal.close()
            return h, rows, note, str(src["path"])

        start = time.time()
        with ThreadPoolExecutor(args.workers) as pool:
            futs = [pool.submit(work, h) for h in pending]
            for n, f in enumerate(as_completed(futs), 1):
                try:
                    h, rows, note, srcpath = f.result()
                except Exception as e:
                    print(f"ERROR archive: {type(e).__name__}: {e}", flush=True)
                    continue
                with lock:
                    state["archives"][h] = {"rows": rows, "note": note, "source": srcpath}
                    if n % 10 == 0 or n == len(futs):
                        save()
                c = Counter(r["status"] for r in rows)
                if note or any(k not in ("exact", "patched") for k in c):
                    print(f"[{n}/{len(futs)}] {archives[h]['Name'][:70]}: {dict(c)} {note}", flush=True)
                elif n % 25 == 0:
                    print(f"[{n}/{len(futs)}] {time.time() - start:.0f}s", flush=True)
        save()

        for d in bsas:
            staged = BSA_STAGING / d["TempID"]
            files, missing = [], []
            for fs in d["FileStates"]:
                p = staged / fs["Path"]
                (files if os.path.exists(long_path(p)) else missing).append((fs["Path"], p, fs["FlipCompression"]))
            if not files:
                print(f"BSA {d['To']}: nothing staged, existing file left as is", flush=True)
                continue
            dest = OUT / d["To"]
            os.makedirs(long_path(dest.parent), exist_ok=True)
            write_bsa(dest, d["State"], files)
            state["bsa"][d["To"]] = {"files": len(files), "missing": [m[0] for m in missing]}
            print(f"BSA {d['To']}: {len(files)} files, {len(missing)} missing", flush=True)

        sizes = {x["To"].lower(): x.get("Size", 0) for x in ml["Directives"]}
        for d in merged:
            srcs = [OUT / s["RelativePath"] for s in d["Sources"]]
            bad = [s["RelativePath"] for s, p in zip(d["Sources"], srcs)
                   if not os.path.exists(long_path(p)) or wj_hash_file(p) != s["Hash"]]
            # A changed source is replaced by zero bytes of its original length. If the
            # patch never copies from that span, the output still hashes exactly.
            parts = [b"\0" * sizes[s["RelativePath"].lower()] if s["RelativePath"] in bad
                     else open(long_path(p), "rb").read() for s, p in zip(d["Sources"], srcs)]
            dest = OUT / d["To"]
            tmp = dest.with_name(dest.name + ".merge")
            os.makedirs(long_path(dest.parent), exist_ok=True)
            with open(long_path(tmp), "wb") as out:
                octodiff_apply(io.BytesIO(b"".join(parts)), zf.read(d["PatchID"]), out)
            ok = wj_hash_file(tmp) == d["Hash"]
            if ok:
                os.replace(long_path(tmp), long_path(dest))
            else:
                os.remove(long_path(tmp))
            status = "exact" if ok else ("skipped" if bad else "output_mismatch")
            state["merged"][d["To"]] = {"status": status, "changed_sources": bad}
            print(f"MERGE {d['To']}: {status}" + (f" ({len(bad)} changed sources)" if bad else ""), flush=True)
        save()

    report(ml, state, bsas)


def report(ml, state, bsas):
    REPORTS.mkdir(parents=True, exist_ok=True)
    audit = {r["hash"]: r for r in json.loads((STATE_DIR / "audit.json").read_text(encoding="utf-8"))}
    files = [r for a in state["archives"].values() for r in a["rows"]]
    with open(REPORTS / "files.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["status", "to", "kind", "archive", "source", "detail"])
        w.writeheader()
        for r in sorted(files, key=lambda r: (r["status"] in ("exact", "patched"), r["to"].lower())):
            w.writerow(r)
    per_mod = defaultdict(Counter)
    for r in files:
        per_mod[mod_of(r["to"])][r["status"]] += 1
    with open(REPORTS / "archives.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["archive", "source_kind", "audit_status", "audit_note", "url", "substitute", "installed_from", "files", "exact", "changed", "patch_skipped", "missing"])
        for h, a in sorted(((a["Hash"], a) for a in ml["Archives"]), key=lambda t: t[1]["Name"].lower()):
            st = state["archives"].get(h, {"rows": [], "source": None})
            c = Counter(r["status"] for r in st["rows"])
            au = audit.get(h, {})
            w.writerow([a["Name"], au.get("source"), au.get("status"), au.get("note"), au.get("url"),
                        (au.get("sub") or {}).get("url"), st.get("source"), len(st["rows"]),
                        c["exact"] + c["patched"], c["changed"], c["patch_skipped"] + c["patch_output_mismatch"],
                        c["missing_in_archive"] + c["archive_unavailable"]])
    total = Counter(r["status"] for r in files)
    lines = ["# Elder Souls reconstruction report", "",
             f"Files from archives: {len(files)}", ""]
    lines += [f"- {k}: {v}" for k, v in total.most_common()]
    lines += ["", "## Mods needing attention", "", "| mod | exact | changed | patch skipped | missing |", "|---|---|---|---|---|"]
    for mod, c in sorted(per_mod.items(), key=lambda t: -(sum(t[1].values()) - t[1]["exact"] - t[1]["patched"])):
        bad = sum(c.values()) - c["exact"] - c["patched"]
        if bad:
            lines.append(f"| {mod} | {c['exact'] + c['patched']} | {c['changed']} | {c['patch_skipped'] + c['patch_output_mismatch']} | {c['missing_in_archive'] + c['archive_unavailable']} |")
    lines += ["", "## BSAs", ""]
    for to, b in state.get("bsa", {}).items():
        if b["missing"]:
            lines.append(f"- {to}: {b['files']} packed, {len(b['missing'])} files missing")
    lines += ["", "## zEdit merges", ""]
    for to, m in state.get("merged", {}).items():
        lines.append(f"- {to}: {m['status']}" + (f" ({len(m['changed_sources'])} changed sources: rebuild in zEdit)" if m["changed_sources"] else ""))
    (REPORTS / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"reports written to {REPORTS}")


if __name__ == "__main__":
    main()
