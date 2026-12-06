"""Sync reviewed Classic fix notes to MO2 metadata. Run sync --dry-run first.

The JSON cache is keyed by ledger id; source_hash covers problem and fix text.
Notes use HTML paragraphs with visible owned delimiters. Qt INI escaping is a
separate layer: newlines become \\n, quotes/backslashes are escaped, and values
containing commas, semicolons or equals signs are quoted. Existing plain notes
are escaped only when they first become part of a rich-text notes value.

MO2 2.5.2 NotesTab stores QLineEdit text in comments and HTMLEditor.toHtml()
in notes; ModInfoRegular loads and saves both with QSettings::IniFormat:
https://github.com/ModOrganizer2/modorganizer/blob/v2.5.2/src/modinfodialogtab.cpp
https://github.com/ModOrganizer2/modorganizer/blob/v2.5.2/src/modinforegular.cpp
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import html
import json
import os
from pathlib import Path
import re
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from paths import MO2, instance_path, instance_processes
from install_tools import qsettings_decode, qsettings_encode

LEDGER = Path(__file__).with_name("fixes.toml")
MANIFEST = Path(__file__).with_name("manifest.toml")
CACHE = Path(__file__).with_suffix(".json")
START = "Elder Souls Classic notes:"
END = "End Elder Souls Classic notes."
COMMENT_START = "[Elder Souls]"
COMMENT_END = "[/Elder Souls]"


def source_hash(row: dict) -> str:
    return hashlib.sha256(json.dumps([row["problem"], row["fix"]], ensure_ascii=False).encode()).hexdigest()


def check_cache(rows: list[dict], cache: dict) -> list[str]:
    errors = []
    for row in rows:
        item = cache.get(row["id"], {})
        if item.get("source_hash") != source_hash(row):
            errors.append(f"{row['id']}: missing or stale mod_notes.json entry")
        line = item.get("line")
        if not isinstance(line, str) or not line.strip() or "\n" in line:
            errors.append(f"{row['id']}: missing single-line note")
    return errors


def refresh_cache(rows: list[dict], cache: dict, summarize) -> dict:
    """Use an eval completion callback only for new or changed problem/fix pairs.

    Pass a callback pinned to local/qwen3-1.7b. Review its lines before saving
    the returned dictionary to CACHE. Sync never calls a model.
    """
    result = {}
    for row in rows:
        ident = row["id"]
        if cache.get(ident, {}).get("source_hash") == source_hash(row):
            result[ident] = cache[ident]
            continue
        prompt = (
            "Write one MO2 note under 90 characters. State the specific defect "
            "and what Elder Souls changed. Do not invent an applied fix for a "
            "pending proposal. Return only the note, without quotes or reasoning.\n"
            f"Status: {row['status']}\nProblem: {row['problem']}\nFix: {row['fix']}"
        )
        result[ident] = {"source_hash": source_hash(row), "line": summarize(prompt).strip()}
    return result


def file_index(mods: Path) -> tuple[dict, dict]:
    files, names = defaultdict(set), {}
    for folder in sorted(mods.iterdir()):
        if not folder.is_dir():
            continue
        names[folder.name.casefold()] = folder.name
        for directory, _, filenames in os.walk(folder):
            for filename in filenames:
                relative = (Path(directory) / filename).relative_to(folder).as_posix().casefold()
                if relative == "meta.ini":
                    continue
                files[relative].add(folder.name)
    return files, names


def map_folders(rows: list[dict], manifest: dict, mods: Path) -> tuple[dict, dict, list[str]]:
    files, names = file_index(mods)
    groups, overlays, missing = defaultdict(dict), defaultdict(list), []
    selections = {row["name"]: row for row in manifest.get("mod", [])}
    plugin_files = defaultdict(set)
    merged_sources = defaultdict(set)
    for relative, owners in files.items():
        if relative.endswith((".esp", ".esm", ".esl")):
            plugin_files[Path(relative).name].update(owners)
        if relative.endswith("/merge.json"):
            for owner in owners:
                definition = json.loads((mods / owner / relative).read_text(encoding="utf-8-sig"))
                carrier = files.get(definition["filename"].casefold(), set())
                for source in definition["plugins"]:
                    merged_sources[source["filename"].casefold()].update(carrier)
    for row in rows:
        targets = set()
        if row["mod"].casefold() in names:
            targets.add(names[row["mod"].casefold()])
        for plugin, owners in plugin_files.items():
            if row["mod"] in owners:
                targets.update(merged_sources[plugin])
        for affected in row["affected"]:
            key = affected.replace("\\", "/").casefold()
            targets.update(files.get(key, ()))
            if "/" not in key and re.fullmatch(r"[a-z_][a-z_0-9]*", key):
                targets.update(files.get("scripts/" + key + ".pex", ()))
            for plugin, owners in plugin_files.items():
                if plugin in key:
                    targets.update(owners)
                    targets.update(merged_sources[plugin])
        prose = row["fix"] + " " + row["apply"]
        for name, selection in selections.items():
            if name in prose or row["mod"] in selection.get("replaces", []):
                if name.casefold() in names:
                    targets.add(names[name.casefold()])
        for name in names.values():
            if name.startswith("Elder Souls") and name in prose:
                targets.add(name)
        # Builders often name the plugin instead of its containing patch mod.
        for plugin, owners in plugin_files.items():
            if plugin in prose.casefold() or (
                any(owner.startswith("Elder Souls") for owner in owners)
                and re.search(r"(?<![\w-])" + re.escape(Path(plugin).stem) + r"(?![\w-])", prose, re.I)
            ):
                targets.update(owners)
        if not targets:
            missing.append("fix " + row["id"] + ": no installed folder")
        for target in targets:
            groups[target][row["id"]] = row
    for row in manifest.get("mod", []):
        if "above" not in row:
            continue
        targets = {names[n.casefold()] for n in (row["name"], row["above"]) if n.casefold() in names}
        if not targets:
            missing.append("overlay " + row["name"] + ": no installed folder")
        for target in targets:
            overlays[target].append(row)
    return dict(groups), dict(overlays), missing


def replace_owned(value: str, block: str, start: str, end: str) -> str:
    pattern = re.compile(
        (r"(?:<p\b[^>]*>)?" if start == START else "") + re.escape(start)
        + ".*?" + re.escape(end) + (r"(?:</p>)?" if start == START else ""), re.S
    )
    matches = list(pattern.finditer(value))
    if value.count(start) != len(matches) or value.count(end) != len(matches) or len(matches) > 1:
        raise ValueError("Malformed or duplicate Elder Souls metadata block")
    if matches:
        return pattern.sub(lambda _: block, value, count=1)
    return value + ("\n" if value else "") + block


def update_meta(raw: bytes, comment: str, note: str) -> bytes:
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"
    text = raw.decode(encoding)
    newline = "\r\n" if "\r\n" in text else "\n"
    section = re.search(r"(?mi)^\[General\][^\r\n]*(?:\r?\n|$)", text)
    if not section:
        raise ValueError("meta.ini has no [General] section")
    next_section = re.search(r"(?m)^\[", text[section.end():])
    end = section.end() + next_section.start() if next_section else len(text)
    body = text[section.end():end]
    for key, block, start, stop in (("comments", comment, COMMENT_START, COMMENT_END), ("notes", note, START, END)):
        matches = list(re.finditer(r"(?mi)^" + key + r"[ \t]*=([^\r\n]*)", body))
        if len(matches) > 1:
            raise ValueError(f"Duplicate {key} keys")
        value = matches[0][1] if matches else ""
        # Older instance builders wrote bare commas in plain notes. Quote that
        # text before decoding so the curator's entire sentence survives.
        if "," in value and '"' not in value:
            value = '"' + value + '"'
        previous = qsettings_decode(value)
        if key == "notes" and START not in previous and previous and not re.search(r"<(?:html|p|div|br|!DOCTYPE)\b", previous, re.I):
            previous = "<p>" + html.escape(previous).replace("\n", "<br/>") + "</p>"
        closing = re.search(r"</(?:body|html)>", previous, re.I) if key == "notes" and START not in previous else None
        if closing:
            updated = previous[:closing.start()] + block + previous[closing.start():]
        else:
            updated = replace_owned(previous, block, start, stop)
        if key == "comments":
            updated = updated.replace("\n" + COMMENT_START, " " + COMMENT_START)
        encoded = qsettings_encode(updated)
        if matches:
            match = matches[0]
            body = body[:match.start(1)] + encoded + body[match.end(1):]
        else:
            body += (newline if body and not body.endswith("\n") else "") + key + "=" + encoded + newline
    prefix = text[:section.end()]
    if not prefix.endswith("\n"):
        prefix += newline
    return (prefix + body + text[end:]).encode(encoding)


def blocks(rows: dict, overlays: list[dict], cache: dict) -> tuple[str, str]:
    lines = []
    for ident, row in sorted(rows.items()):
        status = "Pending: " if row["status"] == "pending" else ""
        lines.extend([status + cache[ident]["line"], "Recheck: " + row["recheck"], "Fix id: " + ident])
    for overlay in overlays:
        lines.extend(["ES overlay: " + overlay["name"], overlay["why"], "Recheck: compare this overlay after updating " + overlay["above"] + "."])
    summary = f"ES: {len(rows)} fixes, recheck on update" if rows else "ES overlay: " + overlays[0]["why"].split(". ", 1)[0]
    return (COMMENT_START + " " + summary + " " + COMMENT_END,
            "<p>" + START + "</p>\n" + "\n".join("<p>" + html.escape(line) + "</p>" for line in lines) + "\n<p>" + END + "</p>")


def sync(instance: Path, rows: list[dict], manifest: dict, cache: dict, dry: bool) -> tuple[int, list[str]]:
    errors = check_cache(rows, cache)
    if errors:
        raise ValueError("\n".join(errors))
    if not dry and instance_processes(instance):
        raise ValueError("Close MO2 and Skyrim in the selected instance first")
    mods = instance_path(instance, "mod_directory", instance / "mods")
    groups, overlays, missing = map_folders(rows, manifest, mods)
    prepared = []
    for name in sorted(groups.keys() | overlays.keys()):
        path = mods / name / "meta.ini"
        original = path.read_bytes() if path.exists() else None
        try:
            updated = update_meta(original or b"[General]\n", *blocks(groups.get(name, {}), overlays.get(name, []), cache))
        except ValueError as error:
            raise ValueError(f"{path}: {error}") from error
        if original != updated:
            prepared.append((path, original, updated))
    if not dry:
        if instance_processes(instance):
            raise ValueError("MO2 or Skyrim started while preparing notes")
        for path, original, updated in prepared:
            if (path.read_bytes() if path.exists() else None) != original:
                raise ValueError(f"Metadata changed while preparing notes: {path}")
            pending = path.with_name(f"meta.ini.es-notes-{os.getpid()}.pending")
            try:
                pending.write_bytes(updated)
                pending.replace(path)
            finally:
                pending.unlink(missing_ok=True)
    return len(prepared), missing


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["sync"])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--instance", type=Path, default=MO2)
    args = parser.parse_args(argv)
    try:
        rows = tomllib.loads(LEDGER.read_text(encoding="utf-8"))["fix"]
        manifest = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
        cache = json.loads(CACHE.read_text(encoding="utf-8"))
        count, missing = sync(args.instance.resolve(), rows, manifest, cache, args.dry_run)
        for message in missing:
            print("UNMAPPED " + message)
        print(f"{'Would update' if args.dry_run else 'Updated'} {count} mod metadata files")
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
