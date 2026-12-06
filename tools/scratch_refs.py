"""List scratch paths referenced by tracked text and scratch scripts outside repository copies.

Before a purge, run python tools/scratch_refs.py --check .scratch/FOLDER.
Exit 1 means a reference overlaps the folder. Exit 2 means the scan failed.
"""
from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass
import fnmatch
import os
from pathlib import Path
import re
import subprocess
import warnings
import sys

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = {".py", ".ps1", ".sh", ".cmd", ".bat", ".vbs", ".js", ".ts", ".mjs", ".cjs"}
TOKEN = re.compile(r'''(?<![\w])\.scratch(?:[/\\]+[^\s`"'<>|,;()]+)*''')
QUOTED = re.compile(r'''[`"']([^`"'\n]*\.scratch[/\\][^`"'\n]*)[`"']''')


@dataclass(frozen=True, order=True)
class Reference:
    source: str
    line: int
    pattern: str


def normalize(value: str) -> str | None:
    value = re.sub(r"[/\\]+", "/", value)
    match = re.search(r"(?:^|/)\.scratch(?:/|$)", value)
    if not match:
        return None
    value = value[match.start():].lstrip("/").rstrip("/.: ")
    return value if ".." not in value.split("/") else None


def path_expression(node: ast.AST) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.Add)):
        separator = "/" if isinstance(node.op, ast.Div) else ""
        return path_expression(node.left) + separator + path_expression(node.right)
    if isinstance(node, ast.Call) and node.args:
        return path_expression(node.args[0])
    if isinstance(node, ast.JoinedStr):
        return "".join(path_expression(part) for part in node.values)
    return "*"


def references(source: str, content: str) -> list[Reference]:
    found = set()
    for number, line in enumerate(content.splitlines(), 1):
        for match in TOKEN.finditer(line):
            pattern = normalize(match.group())
            if pattern:
                found.add(Reference(source, number, pattern))
        for match in QUOTED.finditer(line):
            pattern = normalize(match.group(1))
            if pattern and not any(mark in pattern for mark in (" = ", " / ", " + ")):
                found.add(Reference(source, number, pattern))
    if source.endswith(".py"):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)
                tree = ast.parse(content, filename=source)
        except SyntaxError:
            tree = None
        if tree:
            children = {id(child) for parent in ast.walk(tree) if isinstance(parent, (ast.BinOp, ast.Call))
                        for child in ast.iter_child_nodes(parent)}
            for node in ast.walk(tree):
                if isinstance(node, (ast.BinOp, ast.Call, ast.Constant, ast.JoinedStr)) and id(node) not in children:
                    pattern = normalize(path_expression(node))
                    if pattern:
                        found.add(Reference(source, node.lineno, pattern))
    return sorted(found)


def overlaps(pattern: str, folder: str, *, file: bool = False) -> bool:
    """Match anchored templates, requiring a complete path match in file mode."""
    if pattern == ".scratch":
        return folder == pattern
    parts, target = pattern.split("/"), folder.split("/")
    if len(parts) < 2 or any(mark in parts[1] for mark in "*?["):
        return False

    def match(left: list[str], right: list[str]) -> bool:
        if not left or not right:
            if file:
                return not right and all(part == "**" for part in left)
            return True
        if left[0] == "**":
            return match(left[1:], right) or match(left, right[1:])
        return fnmatch.fnmatchcase(right[0].casefold(), left[0].casefold()) and match(left[1:], right[1:])

    return match(parts, target)


def scan(root: Path) -> list[Reference]:
    names = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode().split("\0")
    own = {"tools/scratch_refs.py", "tools/test_scratch_refs.py"}
    sources = {root / name for name in names
               if name and not name.startswith(("plugins/extern/", ".scratch/")) and name not in own}
    scratch = root / ".scratch"
    for directory, dirs, files in os.walk(scratch, followlinks=False):
        parent = Path(directory)
        if (parent / "AGENTS.md").is_file() and (parent / "tools" / "scratch_refs.py").is_file():
            dirs[:] = []
            continue
        dirs[:] = [name for name in dirs if name != ".git" and not (parent / name).is_symlink()]
        sources.update(parent / name for name in files if Path(name).suffix.lower() in SCRIPTS)
    found = set()
    for path in sorted(sources):
        if not path.is_file() or path.is_symlink():
            continue
        data = path.read_bytes()
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            content = data.decode("utf-16", "replace")
        elif b"\0" in data[:8192]:
            continue
        else:
            content = data.decode("utf-8-sig", "replace")
        found.update(references(path.relative_to(root).as_posix(), content))
    return sorted(found)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", metavar="FOLDER", help="refuse a referenced folder; a bare name means .scratch/NAME")
    parser.add_argument("--file", action="store_true", help="with --check, retain exact-file and filename-glob references, not bare ancestor-directory references")
    args = parser.parse_args(argv)
    if args.file and not args.check:
        parser.error("--file requires --check")
    folder = None
    if args.check:
        target = Path(args.check)
        if target.is_absolute():
            try:
                target = target.resolve().relative_to(ROOT.resolve())
            except ValueError:
                parser.error("folder must be under this repo's .scratch")
        value = target.as_posix().replace("\\", "/").removeprefix("./")
        folder = normalize(value if value.startswith(".scratch") else ".scratch/" + value)
        if not folder:
            parser.error("folder must be under .scratch, without parent traversal")
    try:
        rows = scan(ROOT)
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"scratch_refs: {error}", file=sys.stderr)
        return 2
    rows = [row for row in rows if folder is None or overlaps(row.pattern, folder, file=args.file)]
    for row in rows:
        print(f"{row.source}:{row.line}: {row.pattern}")
    print(f"{len(rows)} scratch references" + (f" overlapping {folder}" if folder else ""))
    return int(bool(folder and rows))


if __name__ == "__main__":
    sys.exit(main())
