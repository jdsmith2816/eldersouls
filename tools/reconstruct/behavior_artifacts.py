"""Find Nemesis/FNIS artifacts in the instance's mod folders and put the source archives' files back.

Nemesis ran inside MO2's virtual Data folder, so a behavior file it regenerated was written in
place into whichever mod already provided it, and Wabbajack later recorded those files as
patched or inline. Pandora must start from clean inputs, so every such file goes back to its
source archive's version (RESTORE) or, when no archive ships it, is removed (DELETE).

A file is a candidate when its mod-relative path matches one of RULES and either
  - its directive is not a plain FromArchive copy (PatchedFromArchive, InlineFile, ...), or
  - its directive copies a file out of an engine archive (the archives behind ENGINE_MODS), or
  - no directive accounts for it (live scan of every mod folder and overwrite).
FromArchive copies from any other archive are archive files by definition and are never touched.

A candidate is Nemesis output when Nemesis writes its path: <dir>\\<name>.hkx for every
Nemesis_<name>[_Project].xml template under meshes\\ (the list's own templates), plus FIXED_OUTPUTS
and PCEA_DIR. Anything else is KEEP. ENGINE_MODS are reported, never changed.

  RESTORE  Nemesis output whose same-path archive entry differs from the live file
  DELETE   Nemesis output present on disk that no source archive of the mod ships
  CLEAN    already equal to the archive entry          ABSENT   already gone
  KEEP     not Nemesis output, or no unambiguous archive entry (reason given)

usage: python behavior_artifacts.py [--apply]
  default  write the report to REPORT and change nothing
  --apply  back up every file it touches to BACKUP/<mod>/<path>
           (first copy wins, so reruns keep the original), restore or delete, verify each
           restored file's hash against the archive entry, then rewrite the report
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from wjlib import BsaReader, long_path, wj_hash_bytes, wj_hash_file

from paths import MO2, ROOT, SEVENZIP, STATE_DIR, WABBAJACK

MODS = MO2 / "mods"
REPORT = ROOT / ".scratch" / "behavior_artifacts.md"
BACKUP = ROOT / ".scratch" / "behavior_artifacts_backup"
TMP = STATE_DIR / "tmp" / "behavior_artifacts"
ENGINE_MODS = {"nemesis", "elder souls - nemesis output"}
NEMESIS_SRC = "Nemesis source (github.com/ShikyoKira/Project-New-Reign---Nemesis-Main @ 5254389)"

RULES = [
    ("Havok project, character, behavior and skeleton files",
     r"meshes\\(?!(?:.+\\)?animations\\).+\.hkx",
     "update/updateprocess.cpp:644-653 registers every Nemesis_<name>[_Project].xml under meshes\\ as a "
     "behavior file; generate/behaviorsubprocess.cpp:1795-1811 writes <dir>\\<name>.hkx or copies "
     "cached_behaviors over it; generate/addanims.cpp:33-60 registers animations into characters\\defaultmale "
     "and characters female\\defaultfemale. skeleton.hkx is only read (behaviorprocess_utility.cpp:135-201) "
     "and is matched so a patched copy surfaces"),
    ("animation data",
     r"meshes\\animation(?:set)?data(?:singlefile\.txt|\\.+)",
     "generate/animdatasubprocess.cpp:943-950 and animsetdatasubprocess.cpp:622-629 write "
     "meshes\\animationdatasinglefile.txt and meshes\\animationsetdatasinglefile.txt; the loose "
     "animationdata folders are FNIS-era inputs to them"),
    ("Nemesis templates and lists",
     r"(?:.+\\)?nemesis_[^\\]+\.(?:xml|txt)",
     "Nemesis patch inputs (updateprocess.cpp:636-653); a non-archive copy is an edited input"),
    ("FNIS plugins",
     r"(?:.+\\)?fnis[^\\]*\.esp|nemesis pcea\.esp",
     "FNIS generator plugin (the list's Elder Souls - Nemesis Output ships FNIS.esp); Nemesis PCEA.esp is "
     "the PCEA plugin Nemesis reads (generate/playerexclusive.cpp:181)"),
    ("engine scripts",
     r"scripts\\(?:fnis|nemesis_)[^\\]*\.pex|scripts\\source\\(?:fnis|nemesis_)[^\\]*\.psc",
     "generate/behaviorprocess.cpp:860 copies FNBE.pex to scripts\\FNIS.pex; alternateanimation.cpp:124 and "
     "playerexclusive.cpp:366 compile Nemesis_AA_Core.pex and Nemesis_PCEA_Core.pex"),
    ("PCEA animations",
     r"meshes\\actors\\character\\animations\\nemesis_pcea\\pcea_animations\\.+",
     "generate/playerexclusive.cpp:56,110-114 deletes and refills this folder every run"),
    ("FNIS lists and generator output",
     r"(?:.+\\)?fnis_[^\\]+_list\.txt|tools\\generatefnis_for_users\\.+",
     "FNIS animation lists (read by Nemesis, generate/generator_utility.cpp:298) and GenerateFNIS output"),
]
ARTIFACT = re.compile("|".join(f"(?:{r})" for _, r, _ in RULES), re.I)
FIXED_OUTPUTS = {"meshes\\animationdatasinglefile.txt", "meshes\\animationsetdatasinglefile.txt",
                 "scripts\\fnis.pex", "scripts\\nemesis_aa_core.pex", "scripts\\nemesis_pcea_core.pex"}
PCEA_DIR = "meshes\\actors\\character\\animations\\nemesis_pcea\\pcea_animations\\"
TEMPLATE = re.compile(r"^(meshes\\(?:.+\\)?)nemesis_(.+?)(?:_project)?\.xml$", re.I)


@dataclass
class Entry:
    """A file inside a downloaded archive: inner = (path,) or (nested .bsa path, path in bsa)."""
    archive_hash: str
    archive_path: Path
    inner: tuple
    exact_archive: bool

    def label(self):
        return f"{self.archive_path.name} : {' > '.join(self.inner)}"


@dataclass
class Row:
    mod: str
    path: str                 # mod-relative, as on disk or in the directive
    kind: str                 # directive type, or "(no directive)"
    live: Path
    entry: Entry | None = None
    entry_hash: str | None = None
    action: str = ""
    reason: str = ""


class Archives:
    def __init__(self):
        self.listings = {}
        self.bsas = {}
        self.cache = {}

    def _run(self, *args):
        p = subprocess.run([str(SEVENZIP), *args], capture_output=True)
        if p.returncode != 0:
            raise RuntimeError(f"7z {' '.join(args[:3])}: {p.stderr.decode(errors='replace')[-300:]}")
        return p.stdout

    def entries(self, ahash, path):
        """[(inner tuple, lowercase path used for matching)]"""
        if ahash in self.listings:
            return self.listings[ahash]
        out = []
        if path.suffix.lower() not in (".esp", ".esm", ".esl", ".bsa"):
            block = {}
            for line in self._run("l", "-slt", "-ba", "-sccUTF-8", str(path)).decode("utf-8", "replace").splitlines() + [""]:
                if " = " in line:
                    k, _, v = line.partition(" = ")
                    block[k] = v
                elif block:
                    if block.get("Folder") != "+" and "Path" in block:
                        out.append(((block["Path"],), block["Path"].lower()))
                    block = {}
            for (inner,), low in list(out):
                if low.endswith(".bsa"):
                    bsa = self._bsa(ahash, path, inner)
                    out += [((inner, p), p) for p in bsa.files]
        self.listings[ahash] = out
        return out

    def _bsa(self, ahash, path, inner):
        key = (ahash, inner.lower())
        if key not in self.bsas:
            TMP.mkdir(parents=True, exist_ok=True)
            dest = TMP / f"{len(self.bsas)}.bsa"
            dest.write_bytes(self._run("e", "-so", "-spd", str(path), inner))
            self.bsas[key] = BsaReader(dest)
        return self.bsas[key]

    def read(self, e):
        key = (e.archive_hash, e.inner)
        if key not in self.cache:
            if len(e.inner) == 1:
                self.cache[key] = self._run("e", "-so", "-spd", str(e.archive_path), e.inner[0])
            else:
                self.cache[key] = self._bsa(e.archive_hash, e.archive_path, e.inner[0]).read(e.inner[1])
        return self.cache[key]

    def close(self):
        for b in self.bsas.values():
            b.close()
        shutil.rmtree(long_path(TMP), ignore_errors=True)


def split_to(to):
    """'mods\\<mod>\\<path>' -> (mod, path)"""
    _, mod, path = to.split("\\", 2)
    return mod, path


def nemesis_writes(path, templates):
    low = path.lower()
    return low in FIXED_OUTPUTS or low.startswith(PCEA_DIR) or low in templates


def load():
    with zipfile.ZipFile(WABBAJACK) as zf:
        ml = json.loads(zf.read("modlist"))
    state = json.loads((STATE_DIR / "install_state.json").read_text(encoding="utf-8"))
    sources = {h: s for h, s in state["sources"].items() if Path(s["path"]).exists()}
    game_archives = {a["Hash"] for a in ml["Archives"] if a["State"]["$type"].startswith("GameFileSource")}
    names = {a["Hash"]: a["Name"] for a in ml["Archives"]}
    directives = [d for d in ml["Directives"] if d["To"].lower().startswith("mods\\") and d["To"].count("\\") >= 2]
    return directives, sources, game_archives, names


def build_rows(archives):
    directives, sources, game_archives, names = load()
    engine_archives = {d["ArchiveHashPath"][0] for d in directives
                       if "ArchiveHashPath" in d and split_to(d["To"])[0].lower() in ENGINE_MODS}
    templates = set()
    engine_hashes = {}
    mod_archives = defaultdict(set)
    known = set()
    list_mods = set()
    for d in directives:
        mod, path = split_to(d["To"])
        known.add((mod.lower(), path.lower()))
        list_mods.add(mod.lower())
        m = TEMPLATE.match(path)
        if m:
            templates.add(f"{m.group(1)}{m.group(2)}.hkx".lower())
        if mod.lower() in ENGINE_MODS:
            engine_hashes.setdefault(d["Hash"], f"{mod}\\{path}")
        elif d["$type"].startswith("FromArchive,"):
            h = d["ArchiveHashPath"][0]
            if h not in engine_archives and h not in game_archives and h in sources:
                mod_archives[mod.lower()].add(h)

    rows, engine_rows = [], []
    for d in directives:
        mod, path = split_to(d["To"])
        kind = d["$type"].split(",")[0]
        hp = d.get("ArchiveHashPath")
        if mod.lower() in ENGINE_MODS:
            if kind != "FromArchive":
                engine_rows.append(Row(mod, path, kind, MODS / mod / path, action="EXCLUDED",
                                       reason="engine mod; Pandora replaces it"))
            continue
        from_engine = kind == "FromArchive" and hp[0] in engine_archives
        if not ARTIFACT.fullmatch(path) or (kind == "FromArchive" and not from_engine):
            continue
        row = Row(mod, path, kind, MODS / mod / path)
        if from_engine:
            row.reason = f"copied from engine archive {names[hp[0]]} : {hp[-1]}"
        rows.append((row, hp))

    for folder in sorted(p for p in MODS.iterdir() if p.is_dir()) + [MO2 / "overwrite"]:
        mod = folder.name
        for dirpath, _, files in os.walk(long_path(folder)):
            for fn in files:
                path = os.path.relpath(os.path.join(dirpath, fn), long_path(folder))
                if not ARTIFACT.fullmatch(path) or (mod.lower(), path.lower()) in known:
                    continue
                row = Row(mod, path, "(no directive)", folder / path)
                if mod.lower() in ENGINE_MODS:
                    row.action, row.reason = "EXCLUDED", "engine mod; Pandora replaces it"
                    engine_rows.append(row)
                elif folder.parent == MODS and mod.lower() not in list_mods:
                    row.action, row.reason = "KEEP", "mod is not in the 1.5.3 list"
                    rows.append((row, None))
                else:
                    rows.append((row, None))

    for row, hp in rows:
        if not row.action:
            classify(row, hp, archives, sources, mod_archives, templates, engine_hashes)
    return [r for r, _ in rows], engine_rows


def classify(row, hp, archives, sources, mod_archives, templates, engine_hashes):
    live_hash = wj_hash_file(row.live) if row.live.exists() else None
    notes = [row.reason] if row.reason else []
    if live_hash is None:
        notes.append("not on disk")
    elif live_hash in engine_hashes:
        notes.append(f"live file is identical to {engine_hashes[live_hash]}")
    row.reason = "; ".join(notes)
    low = row.path.lower()
    found = []
    for h in sorted(mod_archives.get(row.mod.lower(), ())):
        src = sources[h]
        for inner, path in archives.entries(h, Path(src["path"])):
            if path == low or path.endswith("\\" + low):
                found.append(Entry(h, Path(src["path"]), inner, src["exact"]))
    if hp and len(hp) > 1:
        preferred = [e for e in found if e.archive_hash == hp[0] and [p.lower() for p in e.inner] == [p.lower() for p in hp[1:]]]
        if preferred:
            found = preferred
    if found:
        hashes = {wj_hash_bytes(archives.read(e)) for e in found}
        if len(hashes) > 1:
            row.action = "KEEP"
            row.reason = "ambiguous: archive entries differ: " + "; ".join(e.label() for e in found)
            return
        row.entry, row.entry_hash = found[0], hashes.pop()
    if not nemesis_writes(row.path, templates):
        row.action = "CLEAN" if live_hash and live_hash == row.entry_hash else "KEEP"
        if row.action == "KEEP":
            row.reason = "Nemesis does not write this path" + (f"; {row.reason}" if row.reason else "")
        return
    if row.entry:
        row.action = "CLEAN" if live_hash == row.entry_hash else "RESTORE"
    else:
        row.action = "DELETE" if live_hash else "ABSENT"


def apply(rows, archives):
    for row in rows:
        if row.action not in ("RESTORE", "DELETE"):
            continue
        backup = BACKUP / row.mod / row.path
        if row.live.exists() and not backup.exists():
            os.makedirs(long_path(backup.parent), exist_ok=True)
            shutil.copy2(long_path(row.live), long_path(backup))
        if row.action == "DELETE":
            os.remove(long_path(row.live))
            print(f"deleted   {row.mod}\\{row.path}")
            continue
        os.makedirs(long_path(row.live.parent), exist_ok=True)
        with open(long_path(row.live), "wb") as f:
            f.write(archives.read(row.entry))
        if wj_hash_file(row.live) != row.entry_hash:
            raise SystemExit(f"hash mismatch after restore: {row.mod}\\{row.path}")
        print(f"restored  {row.mod}\\{row.path}  <- {row.entry.label()}")


def cell(s):
    return str(s).replace("|", "\\|")


def write_report(rows, engine_rows):
    order = {"RESTORE": 0, "DELETE": 1, "KEEP": 2, "CLEAN": 3, "ABSENT": 4}
    rows = sorted(rows, key=lambda r: (order[r.action], r.mod.lower(), r.path.lower()))
    counts = Counter(r.action for r in rows)
    lines = ["# Behavior-engine artifacts in mod folders", "",
             "Generated by `tools/reconstruct/behavior_artifacts.py`. Actions: "
             + ", ".join(f"{a} {counts[a]}" for a in order) + f"; engine-mod rows {len(engine_rows)}.", "",
             "## Rules", "", f"Evidence cites the {NEMESIS_SRC}.", ""]
    lines += [f"- **{name}** `{rx}`: {why}" for name, rx, why in RULES]
    lines += ["", "Nemesis output means a path Nemesis writes: `<dir>\\<name>.hkx` for each `Nemesis_<name>[_Project].xml` "
              "under `meshes\\` in the list, plus " + ", ".join(f"`{p}`" for p in sorted(FIXED_OUTPUTS)) + f" and `{PCEA_DIR}`.", ""]
    for title, subset in (("Directive rows", [r for r in rows if r.kind != "(no directive)"]),
                          ("Live files no directive accounts for", [r for r in rows if r.kind == "(no directive)"])):
        lines += [f"## {title}", "", "| Action | Mod | Path | Directive | Same path in source archive | Reason |",
                  "|---|---|---|---|---|---|"]
        for r in subset:
            src = r.entry.label() + ("" if r.entry.exact_archive else " (substitute archive)") if r.entry else "no"
            lines.append(f"| {r.action} | {cell(r.mod)} | {cell(r.path)} | {r.kind} | {cell(src)} | {cell(r.reason)} |")
        lines.append("")
    lines += ["## Engine mods (reported, not changed)", "", "| Mod | Path | Directive |", "|---|---|---|"]
    lines += [f"| {cell(r.mod)} | {cell(r.path)} | {r.kind} |" for r in engine_rows]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"report: {REPORT}  " + ", ".join(f"{a} {counts[a]}" for a in order))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    archives = Archives()
    try:
        rows, engine_rows = build_rows(archives)
        if args.apply:
            apply(rows, archives)
            rows, engine_rows = build_rows(archives)
        write_report(rows, engine_rows)
    finally:
        archives.close()


if __name__ == "__main__":
    main()
