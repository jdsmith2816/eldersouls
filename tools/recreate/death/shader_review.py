"""Collect the latest entry-shaders evidence for every entry-review capture into one review page.

For each capture in plugins/elder-souls-death/entry-review.json this reads the newest result.json under
the entry-shaders row folder and its runtime.jsonl and native log, then writes shader-review.md with the
reference, domain, kind, catalogue shader, outcome, the controller's queried domain, the shaders the
native plugin logged attaching, the offline expectation from entry_windows.py, and the default and four
candidate screenshots. With Pillow installed it also writes one contact sheet per domain (split into
pages). A capture without a result is listed as missing.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[3]
RUNTIME = ROOT / ".scratch/death-fix/runtime"
LABELS = ("shader-default", "shader-candidate-0", "shader-candidate-1", "shader-candidate-2", "shader-candidate-3")
CONTEXT = "disabled-entry-context"
CAPTURE_LABEL = re.compile(r"\d{4}-(" + "|".join(LABELS + (CONTEXT,)) + r")")
FOG = re.compile(r"Entry fog: reference=([0-9A-Fa-f]{8}), domain=(-?\d+), shader=([0-9A-Fa-f]{8})")
UNATTACHED = re.compile(r"Entry shader could not attach: reference=([0-9A-Fa-f]{8}), shader=([0-9A-Fa-f]{8})")
QUERIES = ("EntryWarningDomain", "ScriptedEntryWarningDomain")
THUMB = (256, 144)
CAPTION = 16
SHEET_ROWS = 20


@dataclass
class Review:
    """One capture's catalogue identity and the evidence its latest run left."""
    entry: dict
    result: dict | None = None
    folder: Path | None = None
    shots: dict[str, Path] = field(default_factory=dict)
    query: dict | None = None
    logged: list[str] = field(default_factory=list)
    expected: int | None = None

    @property
    def status(self) -> str:
        return self.result["status"] if self.result else "missing"

    @property
    def reason(self) -> str:
        if not self.result:
            return "no entry-shaders result.json for this capture"
        return self.result.get("reason") or self.result.get("error") or ""


def latest_results(rows: Path) -> dict[str, tuple[Path, dict]]:
    """The newest result.json per capture ID, by start time and then folder name."""
    latest: dict[str, tuple[tuple, Path, dict]] = {}
    for path in rows.glob("*/result.json"):
        result = json.loads(path.read_text(encoding="utf-8"))
        capture = result.get("entry")
        key = (result.get("started", ""), path.parent.name)
        if capture and (capture not in latest or key > latest[capture][0]):
            latest[capture] = (key, path.parent, result)
    return {capture: (folder, result) for capture, (_, folder, result) in latest.items()}


def calls(folder: Path) -> list[dict]:
    path = folder / "runtime.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def screenshots(folder: Path, log: list[dict]) -> dict[str, Path]:
    """Map each capture label to its retained file: the DevBench path's name under screenshots/, as retain() copies it."""
    shots = {}
    for call in log:
        match = CAPTURE_LABEL.fullmatch(call.get("label", ""))
        response = call.get("response") or {}
        source = response.get("realPath") or response.get("path")
        if call.get("tool") == "capture" and match and source:
            path = folder / "screenshots" / re.split(r"[\\/]", source)[-1]
            if path.is_file():
                shots[match[1]] = path
    for path in sorted((folder / "screenshots").glob("*")):
        match = CAPTURE_LABEL.search(path.stem)
        if match:
            shots.setdefault(match[1], path)
    return shots


def runtime_reference(log: list[dict], identity: str) -> int | None:
    plugin, local = identity.rsplit(":", 1)
    for call in log:
        args = call.get("args") or {}
        if args.get("function") == "GetFormFromFile" and args.get("args") == [int(local, 16), plugin]:
            returned = (call.get("response") or {}).get("returned") or {}
            if returned.get("formId"):
                return int(returned["formId"], 16)
    return None


def native_shaders(folder: Path, reference: int | None, names: dict[int, str]) -> list[str]:
    """Shaders the native plugin logged attaching (or failing to attach) to the entry, in order."""
    path = folder / "log-ElderSoulsDeath.log"
    if reference is None or not path.is_file():
        return []
    logged = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        fog, failed = FOG.search(line), UNATTACHED.search(line)
        if fog and int(fog[1], 16) == reference:
            logged.append(f"{names.get(int(fog[3], 16), fog[3])} (domain {fog[2]})")
        elif failed and int(failed[1], 16) == reference:
            logged.append(f"{names.get(int(failed[2], 16), failed[2])} failed to attach")
    return logged


def expectation(windows: dict, capture: str, save: str | None) -> int | None:
    """entry_windows.py's offline shader domain for the capture in the save the row loaded."""
    row = windows.get(capture)
    if not row or not save:
        return None
    if save in row["windows"]:
        return row["windows"][save]["shader"]
    return row["base"]["shader"] if save == "ES228_Base" else None


def collect(catalogue: dict, rows: Path, windows: dict) -> list[Review]:
    names = {int(spec.split()[0].rsplit(":", 1)[1], 16): spec.split()[1] for spec in catalogue["shader_candidates"]}
    latest = latest_results(rows)
    reviews = []
    for entry in catalogue["entries"]:
        review = Review(entry)
        if entry["capture"] in latest:
            review.folder, review.result = latest[entry["capture"]]
            log = calls(review.folder)
            review.shots = screenshots(review.folder, log)
            review.query = next(({"function": call["args"]["function"], "returned": (call.get("response") or {}).get("returned")}
                                 for call in log if (call.get("args") or {}).get("function") in QUERIES), None)
            review.logged = native_shaders(review.folder, runtime_reference(log, entry["reference"]), names)
            review.expected = expectation(windows, entry["capture"], review.result.get("save"))
        reviews.append(review)
    return reviews


def link(path: Path | None, text: str, base: Path) -> str:
    return f"[{text}]({Path(os.path.relpath(path, base)).as_posix()})" if path else ""


def contact_sheets(reviews: list[Review], directory: Path) -> dict[str, list[Path]]:
    """One PNG grid per domain page: a caption row, then the default and four candidates for each capture."""
    from PIL import Image, ImageDraw

    directory.mkdir(parents=True, exist_ok=True)
    sheets: dict[str, list[Path]] = {}
    by_domain: dict[str, list[Review]] = {}
    for review in reviews:
        if any(label in review.shots for label in LABELS + (CONTEXT,)):
            by_domain.setdefault(review.entry["domain"], []).append(review)
    width, height = THUMB
    for domain, items in by_domain.items():
        for page, start in enumerate(range(0, len(items), SHEET_ROWS), 1):
            chunk = items[start:start + SHEET_ROWS]
            sheet = Image.new("RGB", (width * len(LABELS), (height + CAPTION) * len(chunk)), "black")
            draw = ImageDraw.Draw(sheet)
            for row, review in enumerate(chunk):
                top = row * (height + CAPTION)
                expected = "?" if review.expected is None else ("guarded" if review.expected >= 0 else "not guarded")
                draw.text((4, top + 2), f"{review.entry['capture']} {review.entry['reference']} {review.entry['kind']} | "
                                        f"{review.status} | expected {expected} | logged {len(review.logged)}", fill="white")
                for column, label in enumerate(LABELS):
                    path = review.shots.get(label) or (review.shots.get(CONTEXT) if column == 0 else None)
                    if path:
                        with Image.open(path) as image:
                            thumb = image.convert("RGB")
                        thumb.thumbnail(THUMB)
                        sheet.paste(thumb, (column * width, top + CAPTION))
                    draw.text((column * width + 4, top + CAPTION + 2),
                              label.removeprefix("shader-") if path else "no " + label, fill="yellow" if path else "gray")
            path = directory / f"{domain}-{page:02d}.png"
            sheet.save(path)
            sheets.setdefault(domain, []).append(path)
    return sheets


def markdown(reviews: list[Review], sheets: dict[str, list[Path]] | None, base: Path, rows: Path) -> str:
    counts: dict[str, int] = {}
    for review in reviews:
        counts[review.status] = counts.get(review.status, 0) + 1
    lines = ["# Entry shader review", "",
             f"Generated by `python tools/recreate/death/shader_review.py` from the newest result per capture under `{rows.as_posix()}`.",
             "`Query` is the controller domain the runner read; `Native log` lists the shaders ElderSoulsDeath.log reports",
             "attaching to the reference (the ground truth that the shader showed); `Expected` is entry_windows.py's offline",
             "domain for the save the row loaded (>= 0 means a shader should show).", "",
             "Outcomes: " + ", ".join(f"{status} {count}" for status, count in sorted(counts.items())) + f"; {len(reviews)} captures.", ""]
    if sheets is None:
        lines += ["Contact sheets were not written: Pillow is not installed.", ""]
    elif sheets:
        lines += ["## Contact sheets", ""]
        lines += [f"- {domain}: " + ", ".join(link(path, path.name, base) for path in paths) for domain, paths in sheets.items()]
        lines.append("")
    lines += ["## Captures", "",
              "| Capture | Reference | Domain | Kind | Shader | Save | Status | Reason | Query | Native log | Expected | Default | C0 | C1 | C2 | C3 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for review in reviews:
        entry = review.entry
        query = f"{review.query['function']} {review.query['returned']}" if review.query else ""
        shots = [link(review.shots.get(label), label.removeprefix("shader-").replace("candidate-", ""), base) for label in LABELS]
        if not shots[0] and CONTEXT in review.shots:
            shots[0] = link(review.shots[CONTEXT], "context", base)
        lines.append(f"| {entry['capture']} | `{entry['reference']}` | {entry['domain']} | {entry['kind']} | {entry['shader']} | "
                     f"{(review.result or {}).get('save', '')} | {review.status} | {review.reason.replace('|', '/')} | {query} | "
                     f"{'; '.join(review.logged)} | {'' if review.expected is None else review.expected} | " + " | ".join(shots) + " |")
    missing = [review.entry["capture"] for review in reviews if not review.result]
    lines += ["", "## Missing", "", ", ".join(missing) if missing else "None.", ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rows", type=Path, default=RUNTIME / "rows/entry-shaders")
    parser.add_argument("--catalogue", type=Path, default=ROOT / "plugins/elder-souls-death/entry-review.json")
    parser.add_argument("--windows", type=Path, default=ROOT / ".scratch/death-fix/batch-prep/entry-windows.json",
                        help="entry_windows.py output for the Expected column (skipped when absent)")
    parser.add_argument("--out", type=Path, default=RUNTIME / "shader-review.md")
    parser.add_argument("--sheets", type=Path, default=RUNTIME / "shader-review")
    args = parser.parse_args(argv)
    catalogue = json.loads(args.catalogue.read_text(encoding="utf-8"))
    windows = {row["capture"]: row for row in json.loads(args.windows.read_text(encoding="utf-8"))["entries"]} if args.windows.is_file() else {}
    reviews = collect(catalogue, args.rows, windows)
    try:
        sheets = contact_sheets(reviews, args.sheets)
    except ImportError:
        sheets = None
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(markdown(reviews, sheets, args.out.parent, args.rows), encoding="utf-8")
    print(f"{args.out}: {len(reviews)} captures, {sum(1 for review in reviews if not review.result)} missing")


if __name__ == "__main__":
    main()
