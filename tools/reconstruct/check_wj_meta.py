"""Check that a Wabbajack 4 compile of MO2\\ can source every archive in MO2\\downloads.

Reads each downloads\\*.meta and each mods\\*\\meta.ini the way Wabbajack 4.3 does:
  - ini-parser 2.5 as configured in Wabbajack.Installer/IniExtensions.cs: trimmed lines, ';' comments only at
    line start, "[...]" sections, any other line must contain '=' or the parse throws. MO2Compiler loads every
    .meta and every mod meta.ini with no try/catch, so one parse error aborts the compile.
  - DownloadDispatcher.ResolveArchive hands [General] to the downloaders ordered by Priority (stable within a
    priority, in registration order) and takes the first state back; see RESOLVERS.
An archive no downloader resolves is dropped from the compile ("could not be handled by any of the downloaders").
Also checks that every mod meta.ini installationFile names an archive in downloads, so MO2 links the mod.

Usage: python tools\\reconstruct\\check_wj_meta.py   (exit 1 on any problem)
"""
import re
import sys
import unicodedata
from urllib.parse import urlparse

from paths import DOWNLOADS, MO2

SECTION_EXTRA = set("_\"'{}#+;*%()=?&$,:/.-\\~")
# Wabbajack.DTOs/Game/GameRegistry.cs, the games this list uses: MO2ArchiveName -> NexusName.
# GetByMO2ArchiveName compares case-insensitively; GetByNexusName lower-cases the input.
GAMES = {"skyrimse": "skyrimspecialedition", "skyrim": "skyrim"}
CDN_HOSTS = {"wabbajack.b-cdn.net", "authored-files.wabbajack.org", "wabbajack-mirror.b-cdn.net",
             "mirror.wabbajack.org", "wabbajack-patches.b-cdn.net", "patches.wabbajack.org",
             "wabbajacktest.b-cdn.net", "test-files.wabbajack.org"}
GDRIVE_ID = re.compile(r"((?<=id=)[a-zA-Z0-9_-]*)|(?<=/file/d/)[a-zA-Z0-9_-]*")


class ParseError(Exception):
    pass


def section_name(line):
    if not (line.startswith("[") and line.endswith("]")):
        return None
    inner = line[1:-1]
    ok = inner.strip() and all(
        c.isalnum() or c.isspace() or c in SECTION_EXTRA or unicodedata.category(c)[0] in "LPM" for c in inner)
    return inner.strip() if ok else None


def parse_ini(path):
    """IniDataParser.Parse from ini-parser 2.5 with Wabbajack's configuration."""
    text = path.read_bytes().decode("ascii", errors="replace")  # FileIniDataParser.ReadFile defaults to ASCII
    data, cur = {}, None
    for n, raw in enumerate(re.split(r"\r\n|\r|\n", text), 1):
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        name = section_name(line)
        if name is not None:
            cur = data.setdefault(name, {})
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            sec = cur if cur is not None else data.setdefault("", {})
            sec.setdefault(k.strip(), v.strip())  # duplicate keys: first wins
            continue
        raise ParseError(f"line {n}: Unknown file format. Couldn't parse the line: '{line[:80]}'")
    return data


def clean(v):
    return v.lstrip('"').rstrip('"')  # StringExtensions.CleanIniString


def absolute(v):
    """Uri.TryCreate(v, UriKind.Absolute); None when it fails."""
    p = urlparse(v)
    return p if p.scheme and (p.netloc or p.scheme == "file") else None


def nexus(g):
    game, mod, fid = g.get("gameName"), g.get("modID"), g.get("fileID")
    if not (game and game.strip() and mod and mod.strip() and fid and fid.strip()):
        return None
    if game.lower() not in GAMES and game.lower() not in GAMES.values():
        raise ValueError(f"gameName {game!r} is not a game this list uses (Resolve throws)")
    if not re.fullmatch(r"\s*[+-]?\d+\s*", mod) or not re.fullmatch(r"\s*[+-]?\d+\s*", fid):
        raise ValueError(f"modID/fileID not integers: {mod!r} {fid!r} (long.Parse throws)")
    return f"{GAMES.get(game.lower(), game.lower())}/{int(mod)}/{int(fid)}"


def direct(g):
    return absolute(clean(g["directURL"])) if "directURL" in g else None


def cdn(g):
    u = direct(g)
    return u.geturl() if u and u.hostname in CDN_HOSTS else None


def game_file(g):
    return g["gameFile"] if "gameName" in g and "gameFile" in g else None


def mediafire(g):
    u = direct(g)
    return u.geturl() if u and u.hostname == "www.mediafire.com" else None


def mega(g):
    u = clean(g["directURL"]) if "directURL" in g else ""
    return u if u.startswith(("https://mega.nz/#!", "https://mega.nz/file/")) else None


def google_drive(g):
    u = direct(g)
    m = GDRIVE_ID.search(u.geturl()) if u and u.hostname == "drive.google.com" else None
    return m.group(0) if m else None


def moddb(g):
    u = clean(g["directURL"]) if "directURL" in g else ""
    return u if u.startswith("https://www.moddb.com/downloads/start") and absolute(u) else None


def ips4(site):
    def resolve(g):
        if g.get("ips4Site") != site:
            return None
        if "ips4Mod" in g and "ips4File" in g:
            return f"{g['ips4Mod']}/{g['ips4File']}" if re.fullmatch(r"[+-]?\d+", g["ips4Mod"]) else None
        return g.get("ips4Attachment")
    return resolve


def http(g):
    u = direct(g)
    return u.geturl() if u else None


def manual(g):
    u = absolute(clean(g["manualURL"])) if "manualURL" in g else None
    return u.geturl() if u else None


# DownloadDispatcher order: Priority.Normal (Nexus, WabbajackCDN, GameFile, then the manual sources in
# Wabbajack.Downloaders.ManualSources registration order), Priority.Low (Http), Priority.Lowest (Manual).
# Bethesda (Creation Club) needs keys this list never writes and is left out.
RESOLVERS = [("Nexus", nexus), ("WabbajackCDN", cdn), ("GameFile", game_file), ("MediaFire", mediafire),
             ("Mega", mega), ("GoogleDrive", google_drive), ("ModDB", moddb), ("LoversLab", ips4("Lovers Lab")),
             ("VectorPlexus", ips4("Vector Plexus")), ("Http", http), ("Manual", manual)]


def resolve(general):
    """(kind, detail) of the downloader Wabbajack picks; raises ValueError where Resolve throws."""
    for kind, fn in RESOLVERS:
        detail = fn(general)
        if detail is not None:
            return kind, detail
    return None


def check_meta(meta_path):
    """(kind, detail) when the .meta resolves, else (None, reason)."""
    if not meta_path.is_file():
        return None, "no .meta (Wabbajack ignores the archive)"
    try:
        ini = parse_ini(meta_path)
    except ParseError as e:
        return None, f".meta parse error (aborts the compile): {e}"
    if "General" not in ini:
        return None, ".meta has no [General] section"
    try:
        hit = resolve(ini["General"])
    except ValueError as e:
        return None, str(e)
    return hit if hit else (None, "no downloader resolves it")


def qt_unquote(v):
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        v = v[1:-1]
    return re.sub(r'\\(.)', lambda m: {"n": "\n", "r": "\r", "t": "\t", "0": "\0"}.get(m.group(1), m.group(1)), v)


def archives():
    return sorted(p for p in DOWNLOADS.iterdir() if p.is_file() and p.suffix.lower() not in (".meta", ".part"))


def mod_links(names):
    """mod folder -> (installationFile, problem or None) for every non-separator mod with a meta.ini; plus
    the folders that have no meta.ini."""
    links, no_ini = {}, []
    for d in sorted((MO2 / "mods").iterdir()):
        if not d.is_dir() or d.name.endswith("_separator"):
            continue
        p = d / "meta.ini"
        if not p.is_file():
            no_ini.append(d.name)
            continue
        try:
            ini = parse_ini(p)
        except ParseError as e:
            links[d.name] = ("", f"meta.ini parse error (aborts the compile): {e}")
            continue
        inst = qt_unquote(ini.get("General", {}).get("installationFile", ""))
        # An empty installationFile is a mod MO2 never linked (made by hand or by a tool), as in the 1.5.3 list.
        problem = "installationFile not in downloads" if inst and inst not in names else None
        links[d.name] = (inst, problem)
    return links, no_ini


def main():
    files = archives()
    names = {p.name for p in files}
    problems, kinds = [], {}
    for p in files:
        kind, why = check_meta(p.with_name(p.name + ".meta"))
        if kind is None:
            problems.append(f"{why}: {p.name}")
        else:
            kinds[kind] = kinds.get(kind, 0) + 1
    links, no_ini = mod_links(names)
    for mod, (inst, problem) in links.items():
        if problem:
            problems.append(f"{problem}: {mod}: {inst}")
    unlinked = sum(1 for inst, problem in links.values() if not inst and not problem)
    print(f"archives: {len(files)}; resolved: {sum(kinds.values())} "
          f"({', '.join(f'{k} {v}' for k, v in sorted(kinds.items()))}); mod meta.ini: {len(links)} "
          f"(unlinked: {unlinked}; no meta.ini: {len(no_ini)}); problems: {len(problems)}")
    for p in problems:
        print("PROBLEM", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
