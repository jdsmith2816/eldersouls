"""Check repo paths and optional local wording rules.

Scan tracked and new nonignored text, or the selected Git index with --index.
Machine-specific locations and wording rules live in tools/local.toml.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
DRIVE_PATH = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/]")
PATH_EXEMPT = {"tools/local.example.toml", "README.md", "design/ui-overhaul/PRODUCT.md"}


def git(root: Path, *args: str, input: bytes | None = None) -> bytes:
    return subprocess.run(["git", *args], cwd=root, input=input, capture_output=True, check=True).stdout


def repo_text(root: Path, index: bool):
    ignored = set(git(root, "ls-files", "-z", "--cached", "--ignored", "--exclude-standard").decode().split("\0"))
    if index:
        records = git(root, "ls-files", "--stage", "-z").decode().split("\0")
        files = []
        for record in filter(None, records):
            meta, name = record.split("\t", 1)
            mode, oid, stage = meta.split()
            if stage != "0":
                raise ValueError(f"Unmerged index entry: {name}")
            if mode != "160000" and name not in ignored and not name.startswith("plugins/extern/"):
                files.append((name, oid))
        blobs = git(root, "cat-file", "--batch", input="".join(oid + "\n" for _, oid in files).encode())
        offset = 0
        for name, _ in files:
            end = blobs.index(b"\n", offset)
            size = int(blobs[offset:end].split()[-1])
            offset = end + 1
            yield name, blobs[offset:offset + size]
            offset += size + 1
    else:
        names = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard").decode().split("\0")
        for name in sorted(set(filter(None, names)) - ignored):
            path = root / name
            if not name.startswith("plugins/extern/") and path.is_file():
                yield name, path.read_bytes()


def wording_rules(config: Path, section: str = "wording", whole_words: bool = False):
    if not config.is_file():
        return []
    table = tomllib.loads(config.read_text(encoding="utf-8")).get(section, {})
    if not isinstance(table, dict) or not isinstance(table.get("avoid", []), list):
        raise ValueError(f"{section}.avoid must be an array of pattern/reason tables")
    rows = table.get("avoid", [])
    rules = []
    for row in rows:
        if not isinstance(row, dict) or not all(isinstance(row.get(key), str) and row[key].strip()
                                                for key in ("pattern", "reason")):
            raise ValueError(f"{section}.avoid entries need nonempty pattern and reason strings")
        pattern = re.escape(row["pattern"]).replace(r"\*", r"\w*")
        if whole_words:
            pattern = r"(?<![\w./\\])" + pattern + r"(?!\w|\.[A-Za-z0-9_])"
        rules.append((re.compile(pattern, re.IGNORECASE), row["reason"]))
    return rules


def text(data: bytes) -> str | None:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    if b"\0" in data[:8192]:
        return None
    return data.decode("utf-8-sig", "replace")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--index", action="store_true", help="read the selected Git index, including GIT_INDEX_FILE")
    source.add_argument("--message", type=Path, help="check a commit message against the local wording tables")
    parser.add_argument("--local-config", type=Path, default=ROOT / "tools/local.toml")
    args = parser.parse_args(argv)
    paths = wording = 0
    try:
        rules = wording_rules(args.local_config)
        if args.message:
            rules += wording_rules(args.local_config, "commit_wording", whole_words=True)
        sources = [(str(args.message), args.message.read_bytes())] if args.message else repo_text(ROOT, args.index)
        for rel, data in sources:
            decoded = text(data)
            if decoded is None:
                continue
            for n, line in enumerate(decoded.splitlines(), 1):
                if not args.message and rel not in PATH_EXEMPT and DRIVE_PATH.search(line):
                    paths += 1
                    print(f"{rel}:{n}: workstation path: {line.strip()[:160]}")
                for pattern, reason in rules:
                    if pattern.search(line):
                        wording += 1
                        print(f"{rel}:{n}: local wording check: {reason}")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"check_paths: {error}", file=sys.stderr)
        return 1
    print(f"{paths} workstation paths; {wording} local wording findings")
    return int(bool(paths or wording))


if __name__ == "__main__":
    sys.exit(main())
