"""Report config drift for every manifest [[mod]] that succeeds a 1.5.3 mod. Writes nothing under MO2.

For each successor (above/replaces), compares the keys of the config files the 1.5.3 list ran (the old mods' files,
as overridden by any enabled higher-priority mod in the release profile, such as an "ES Config" or "Preset" mod)
with the configs the successor will run (its selected archive files with the manifest's pins applied, as overridden
by those same higher-priority mods). Files are matched by name, ignoring case.

Usage: python tools/upgrade/drift.py [mod name ...] > .scratch\\upgrade_drift.md
"""

from __future__ import annotations

import contextlib
import io
import json
import re
import sys
import tempfile
import tomllib
from pathlib import Path

import apply
from paths import MO2

PROFILE = MO2 / "profiles" / "1. Elder Souls" / "modlist.txt"
CONFIG = re.compile(r"\.(ini|toml|json|cfg)$|\.config\.txt$|BetterJumpingSE\.txt$|hud_extension_config\.txt$", re.I)


def flatten(value, prefix="") -> dict[str, str]:
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            out |= flatten(v, f"{prefix}{k}.")
        return out
    return {prefix[:-1].casefold(): json.dumps(value) if not isinstance(value, str) else value}


def keys(path: Path) -> dict[str, str]:
    text = apply.read_text(path)[0]
    suffix = path.suffix.lower()
    try:
        if suffix == ".toml":
            return flatten(tomllib.loads(text))
        if suffix == ".json":
            return flatten(json.loads(re.sub(r'/\*.*?\*/|//[^\n"]*$', "", text, flags=re.S | re.M)))
    except ValueError as e:
        return {"<parse error>": str(e)}
    out, section = {}, ""
    for line in text.splitlines():
        line = line.strip()
        if not line or line[0] in ";#":
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip() + "."
        elif "=" in line:
            k, v = line.split("=", 1)
            out[(section + k.strip()).casefold()] = re.split(r"\s+[;#]", v.strip())[0].strip().strip('"').casefold()
    return out


def provider(rel: str, mods: list[str]) -> Path | None:
    for mod in mods:
        if (MO2 / "mods" / mod / rel).is_file():
            return MO2 / "mods" / mod / rel
    return None


def configs(folder: Path) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): p.name.casefold() for p in folder.rglob("*")
            if p.is_file() and CONFIG.search(p.name) and p.name.casefold() != "meta.ini"}


def report(entry: dict, enabled: list[str], disabled: set[str]) -> None:
    """Each config is read as the game does: the mod's own file, with the keys of any higher-priority file at the
    same path on top (an "ES Config" mod overrides keys; keys it lacks keep the shipped value)."""
    olds = entry.get("replaces") or [entry["above"]]
    higher = enabled[:enabled.index(olds[0])] if olds[0] in enabled else enabled
    above = [m for m in higher if m not in disabled and m != entry["name"]]
    old, new = {}, {}
    for mod in reversed(olds):
        for rel, name in configs(MO2 / "mods" / mod).items():
            old[name] = [MO2 / "mods" / mod / rel, provider(rel, higher)]
            if "above" in entry:  # the 1.5.3 mod stays enabled below the successor
                new[name] = [MO2 / "mods" / mod / rel, provider(rel, above)]
    with tempfile.TemporaryDirectory() as tmp:
        src = apply.unpack(entry, Path(tmp) / "src", dry=True)
        if src is None or not src.is_dir():
            print(f"## {entry['name']}\n\nnot built or not downloaded\n")
            return
        stage = Path(tmp) / "stage"
        for dest, path in apply.select(src, entry.get("files")).items():
            (stage / dest).parent.mkdir(parents=True, exist_ok=True)
            (stage / dest).write_bytes(path.read_bytes())
        with contextlib.redirect_stdout(io.StringIO()):
            apply.apply_pins(entry, stage, dry=True, staged=True)
        for rel, name in configs(stage).items():
            new[name] = [stage / rel, provider(rel, above)]
        print(f"## {entry['name']} ({'replaces' if 'replaces' in entry else 'above'} {', '.join(olds)})\n")
        for name in sorted(old.keys() | new.keys()):
            a, b = old.get(name, [None, None]), new.get(name, [None, None])
            where = lambda p: p.relative_to(MO2 / "mods").parts[0] if MO2 in p.parents else "successor"
            src_text = lambda pair: " + ".join(where(p) for p in pair if p) or "nothing"
            print(f"- `{name}`: 1.5.3 {src_text(a)}; successor {src_text(b)}")
            ka = {**(keys(a[0]) if a[0] else {}), **(keys(a[1]) if a[1] else {})}
            kb = {**(keys(b[0]) if b[0] else {}), **(keys(b[1]) if b[1] else {})}
            changed = [k for k in sorted(ka.keys() | kb.keys()) if ka.get(k) != kb.get(k)]
            if (not ka or not kb) and len(changed) > 20:
                print(f"  - {len(changed)} keys, only on one side")
                continue
            for k in changed:
                print(f"  - `{k}`: {ka.get(k, '(absent)')!s} -> {kb.get(k, '(absent)')!s}")
        print()


def main() -> None:
    manifest = apply.load_manifest()
    lines = PROFILE.read_text(encoding="utf-8").splitlines()
    enabled = [l[1:] for l in lines if l.startswith("+")]
    disabled = {d["name"] for d in manifest.get("disable", [])} | {n for e in manifest["mod"] for n in e.get("replaces", [])}
    for entry in manifest["mod"]:
        if not sys.argv[1:] or entry["name"] in sys.argv[1:]:
            report(entry, enabled, disabled)


if __name__ == "__main__":
    main()
