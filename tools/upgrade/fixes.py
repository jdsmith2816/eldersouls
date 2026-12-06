"""Validate and report Classic fixes. Instance writes require --write-notes.

Entry template (one [[fix]] per original mod per fix, including pending work):
  id, mod, nexus = { mod, file }, version, affected = [files/records/scripts],
  problem, symptom, fix, apply, classification, status, recheck,
  repo_paths = [application paths], evidence = [repo paths or https links].
Use nexus mod/file 0 only with nexus_reason explaining a non-Nexus or missing source.
Classifications: parity restoration, pre-existing bug, polish, runtime-upgrade breakage.
Status: applied (implemented, not proof of release installation), pending.
"""
from __future__ import annotations

import os
import argparse
from collections import defaultdict
from pathlib import Path, PurePosixPath
import re
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from paths import MO2, instance_processes

LEDGER = Path(__file__).with_suffix(".toml")
START = "Elder Souls Classic fixes:"
END = "End Elder Souls Classic fixes."
TEXT_FIELDS = ("id", "mod", "version", "problem", "symptom", "fix", "apply", "classification", "status", "recheck")
LIST_FIELDS = ("affected", "repo_paths", "evidence")


def validate(data: dict, root: Path = ROOT) -> list[str]:
    errors = []
    if type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        errors.append("schema_version must be 1")
    rows = data.get("fix")
    if not isinstance(rows, list) or not rows:
        return errors + ["fix must be a nonempty array of tables"]
    seen = set()
    for index, row in enumerate(rows, 1):
        label = f"fix {index}"
        if not isinstance(row, dict):
            errors.append(f"{label}: expected a table")
            continue
        for key in TEXT_FIELDS:
            if not isinstance(row.get(key), str) or not row[key].strip():
                errors.append(f"{label}: {key} must be nonempty text")
        ident = row.get("id")
        if isinstance(ident, str):
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", ident):
                errors.append(f"{label}: id must be a lowercase slug")
            if ident in seen:
                errors.append(f"{label}: duplicate id {ident}")
            seen.add(ident)
        mod = row.get("mod")
        if isinstance(mod, str) and (mod in {".", ".."} or any(c in mod for c in '/\\\r\n')):
            errors.append(f"{label}: mod must be one MO2 directory name")
        if row.get("classification") not in ("parity restoration", "pre-existing bug", "polish", "runtime-upgrade breakage"):
            errors.append(f"{label}: invalid classification")
        if row.get("status") not in ("applied", "pending"):
            errors.append(f"{label}: invalid status")
        nexus = row.get("nexus")
        if not isinstance(nexus, dict) or any(type(nexus.get(k)) is not int or nexus[k] < 0 for k in ("mod", "file")):
            errors.append(f"{label}: nexus needs nonnegative integer mod and file")
        elif 0 in (nexus["mod"], nexus["file"]) and (not isinstance(row.get("nexus_reason"), str) or not row["nexus_reason"].strip()):
            errors.append(f"{label}: zero Nexus ids require nexus_reason")
        for key in LIST_FIELDS:
            value = row.get(key)
            if not isinstance(value, list) or not value or any(not isinstance(v, str) or not v.strip() for v in value):
                errors.append(f"{label}: {key} must be a nonempty text array")
                continue
            if key == "affected":
                continue
            for ref in value:
                if key == "evidence" and re.match(r"https?://[^/\s]+/\S*", ref):
                    continue
                path = PurePosixPath(ref.split("#", 1)[0])
                if "\\" in ref or path.is_absolute() or ".." in path.parts or ":" in str(path) or not path.parts:
                    errors.append(f"{label}: unsafe repo path {ref}")
                elif not (root / path).resolve().is_relative_to(root.resolve()) or not (root / path).is_file():
                    errors.append(f"{label}: missing repo file {ref}")
    return errors


def report(rows: list[dict]) -> str:
    groups = defaultdict(list)
    for row in rows:
        groups[row["mod"]].append(row)
    lines = ["# Elder Souls Classic fix ledger", ""]
    for mod, entries in sorted(groups.items(), key=lambda item: item[0].casefold()):
        lines.extend([f"## {mod} ({len(entries)})", ""])
        for row in entries:
            lines.extend([f"### {row['id']} [{row['status']}]", "",
                          f"Version: {row['version']}. Nexus mod {row['nexus']['mod']}, file {row['nexus']['file']}.",
                          f"Classification: {row['classification']}.",
                          f"Affected: {'; '.join(row['affected'])}.",
                          f"Problem: {row['problem']}", f"Player symptom: {row['symptom']}",
                          f"Fix: {row['fix']}", f"Apply: {row['apply']}",
                          f"After update: {row['recheck']}",
                          "Evidence: " + ", ".join(f"[{ref}]({ref})" for ref in row['evidence']), ""])
    return "\n".join(lines)


def notes_block(rows: list[dict]) -> str:
    lines = [START]
    for row in rows:
        lines.extend([f"- {row['id']} [{row['status']}; {row['classification']}; {row['version']}]: {row['fix']}",
                      f"  Apply: {row['apply']}", f"  Recheck: {row['recheck']}"])
    return "\n".join(lines + [END])


def replace_block(notes: str, block: str) -> str:
    pattern = re.compile(r"(?m)^" + re.escape(START) + r"\n.*?^" + re.escape(END) + r"(?=\n|$)", re.S)
    matches = list(pattern.finditer(notes))
    if notes.count(START) != len(matches) or notes.count(END) != len(matches) or len(matches) > 1:
        raise ValueError("Malformed or duplicate Classic notes block; refusing to change notes")
    if matches:
        return pattern.sub(lambda _: block, notes, count=1)
    return notes + ("\n\n" if notes and not notes.endswith("\n") else "\n" if notes else "") + block


def update_meta(raw: bytes, block: str) -> bytes:
    from install_tools import qsettings_decode, qsettings_encode

    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"
    text = raw.decode(encoding)
    newline = "\r\n" if "\r\n" in text else "\n"
    section = re.search(r"(?mi)^\[General\][^\r\n]*(?:\r?\n|$)", text)
    if not section:
        raise ValueError("meta.ini has no [General] section")
    next_section = re.search(r"(?m)^\[", text[section.end():])
    end = section.end() + next_section.start() if next_section else len(text)
    body = text[section.end():end]
    matches = list(re.finditer(r"(?mi)^notes[ \t]*=([^\r\n]*)", body))
    if len(matches) > 1:
        raise ValueError("Duplicate notes keys")
    if matches:
        match = matches[0]
        previous = qsettings_decode(match[1])
        updated = replace_block(previous, block)
        if previous == updated:
            return raw
        body = body[:match.start(1)] + qsettings_encode(updated) + body[match.end(1):]
    else:
        body = (body + newline if body and not body.endswith("\n") else body) + "notes=" + qsettings_encode(block) + newline
    prefix = text[:section.end()]
    if prefix and not prefix.endswith("\n"):
        prefix += newline
    return (prefix + body + text[end:]).encode(encoding)


def write_notes(rows: list[dict], instance: Path) -> int:
    if instance_processes(instance):
        raise ValueError("Close MO2 and Skyrim in the selected instance first; MO2 rewrites meta.ini on exit")
    groups = defaultdict(list)
    for row in rows:
        groups[row["mod"]].append(row)
    prepared = []
    for mod, entries in groups.items():
        path = instance / "mods" / mod / "meta.ini"
        if not path.parent.is_dir():
            raise ValueError(f"Missing original mod directory: {path.parent}")
        original = path.read_bytes() if path.exists() else None
        updated = update_meta(original if original is not None else b"[General]\n", notes_block(entries))
        if updated != original:
            prepared.append((path, original, updated))
    for path, original, updated in prepared:
        if instance_processes(instance):
            raise ValueError("MO2 or Skyrim started; no further notes were written")
        if (path.read_bytes() if path.exists() else None) != original:
            raise ValueError(f"Metadata changed while preparing notes: {path}")
        pending = path.with_name(f"meta.ini.classic-notes-{os.getpid()}.pending")
        try:
            pending.write_bytes(updated)
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)
    return len(prepared)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("check", "report"), nargs="?", default="check")
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--write-notes", action="store_true", help="replace only Classic's notes block; requires closed MO2")
    parser.add_argument("--instance", type=Path, default=MO2)
    args = parser.parse_args(argv)
    try:
        data = tomllib.loads(args.ledger.read_text(encoding="utf-8"))
        errors = validate(data)
        if args.command == "check" and not errors:
            import json
            from mod_notes import CACHE, check_cache
            errors.extend(check_cache(data["fix"], json.loads(CACHE.read_text(encoding="utf-8"))))
        if errors:
            print("\n".join(errors), file=sys.stderr)
            return 1
        if args.command == "report":
            print(report(data["fix"]))
        else:
            print(f"Validated {len(data['fix'])} fixes")
        if args.write_notes:
            print(f"Updated {write_notes(data['fix'], args.instance.resolve())} mod notes")
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
