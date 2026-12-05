"""Compare original and list-built PEX functions outside intended source edits.

Run after script_conflicts.py has exported the conflicting inputs. No compilation,
installation, or MO2 writes occur. The report retains exact and alpha-normalized
opcode hashes; a mismatch is evidence to inspect, not proof of a gameplay defect.
"""
from __future__ import annotations

import argparse
from collections import Counter
import difflib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.audit.script_conflicts import digest, dump, relative, papyrus, BsaReader


def read_input(source):
    path, *member = source.split("::", 1)
    if not member:
        return (ROOT / path).read_bytes()
    reader = BsaReader(ROOT / path)
    try:
        return reader.read(member[0])
    finally:
        reader.close()


def function_lines(source):
    """Map each source line to its containing state/function or property accessor."""
    state, prop, current = "", None, None
    result = []
    for line in source.splitlines():
        clean = line.split(";", 1)[0].strip()
        match = re.match(r"(?:auto\s+)?state\s+(\w+)", clean, re.I)
        if match:
            state = match[1].casefold()
        if re.match(r"endstate\b", clean, re.I):
            state = ""
        match = re.match(r"\w+(?:\[\])?\s+property\s+(\w+)", clean, re.I)
        if match:
            prop = match[1].casefold() if not re.search(r"\bauto(?:readonly)?\b", clean, re.I) else None
        match = re.match(r"(?:\w+(?:\[\])?\s+)?(?:function|event)\s+(\w+)\s*\(", clean, re.I)
        if match:
            name = match[1].casefold()
            current = "@property::" + prop + "." + name if prop and name in ("get", "set") else state + "::" + name
        result.append(current)
        if re.match(r"end(?:function|event)\b", clean, re.I) or re.search(r"\)\s+(?:global\s+)?native\b", clean, re.I):
            current = None
        if re.match(r"endproperty\b", clean, re.I):
            prop = None
    return result


def changed_functions(original, patched):
    def code(source):
        rows = []
        for line, owner in zip(source.splitlines(), function_lines(source)):
            parts = re.findall(r'"(?:[^"\\]|\\.)*"|;.*|[^";]+', line)
            clean = "".join(part for part in parts if not part.startswith(";"))
            tokens = re.findall(r'"(?:[^"\\]|\\.)*"|\w+|[^\s]', clean)
            clean = "".join(t if t.startswith('"') else t.casefold() for t in tokens)
            if clean:
                rows.append((clean, owner))
        return rows
    left, right = code(original), code(patched)
    functions = set()
    for op, a, b, c, d in difflib.SequenceMatcher(None, [r[0] for r in left], [r[0] for r in right], autojunk=False).get_opcodes():
        if op != "equal":
            functions.update(owner for _, owner in left[a:b] + right[c:d] if owner)
    return functions


def functions(data):
    result = {}
    for obj in papyrus.pex(data)["objects"]:
        for state in obj["states"]:
            for fn in state["functions"]:
                result[state["name"].casefold() + "::" + fn["name"].casefold()] = fn
        for prop in obj["properties"]:
            for accessor in ("get", "set"):
                if accessor in prop:
                    result["@property::" + prop["name"].casefold() + "." + accessor] = prop[accessor]
    return result


def body(fn, normalize=False):
    temporaries = {}
    result = []
    for instruction in fn["instructions"]:
        args = []
        for value in instruction["args"]:
            value = dict(value)
            if normalize and value["kind"] == 1:
                name = value["value"].casefold()
                if re.fullmatch(r"::temp\d+", name):
                    name = temporaries.setdefault(name, "::temp" + str(len(temporaries)))
                value["value"] = name
            args.append(value)
        result.append(dict(op=instruction["op"], args=args))
    return result


def compare_functions(original, rebuilt, original_source, patched_source):
    before, after = functions(original), functions(rebuilt)
    intended = changed_functions(original_source, patched_source)
    result = []
    for name in sorted(before.keys() | after.keys()):
        old, new = before.get(name), after.get(name)
        old_body = body(old) if old else []
        new_body = body(new) if new else []
        old_normal = body(old, True) if old else []
        new_normal = body(new, True) if new else []
        old_ops, new_ops = Counter(i["op"] for i in old_body), Counter(i["op"] for i in new_body)
        exact = old_body == new_body
        normalized = old_normal == new_normal
        planned = name in intended
        status = "unchanged" if exact else "identifier_only" if normalized else "intended_change" if planned else "unintended_change"
        result.append(dict(function=name, intended=planned, status=status,
                           original_instructions=len(old_body), rebuilt_instructions=len(new_body),
                           shrank=len(new_body) < len(old_body), missing=new is None,
                           original_sha256=digest(json.dumps(old_body, sort_keys=True).encode()),
                           rebuilt_sha256=digest(json.dumps(new_body, sort_keys=True).encode()),
                           original_normalized_sha256=digest(json.dumps(old_normal, sort_keys=True).encode()),
                           rebuilt_normalized_sha256=digest(json.dumps(new_normal, sort_keys=True).encode()),
                           lost_opcodes=dict(old_ops - new_ops), added_opcodes=dict(new_ops - old_ops)))
    return result


def export_text(sha, out):
    directory = out / "sources" / sha
    sources = list(directory.glob("*.psc"))
    if len(sources) != 1:
        raise ValueError(f"Expected one prior source export below {directory}")
    return sources[0].read_text(encoding="utf-8-sig").replace("\r\n", "\n")


def pairs(instance, out):
    from tools.audit.script_conflicts import release
    from importlib.util import module_from_spec, spec_from_file_location
    spec = spec_from_file_location("audit_script_patch", ROOT / "plugins/elder-souls-death/tools/build_script_overrides.py")
    sys.path.insert(0, str(ROOT / "plugins/elder-souls-death/tools"))
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    manifest = json.loads((ROOT / ".scratch/death-entry/script-overrides.json").read_text(encoding="utf-8"))
    result = []
    for pin in manifest["scripts"]:
        if "winning_pex" not in pin:
            continue
        provider = pin["winning_pex"]
        result.append(dict(group="death", name=Path(pin["output"]).stem,
                           original=provider["path"] + ("::" + provider["member"] if provider.get("member") else ""),
                           original_sha256=pin["winning_pex_sha256"],
                           original_source=pin["upstream_source"], patched_source=pin["source"],
                           rebuilt=relative(instance / "mods/Elder Souls - Death" / pin["output"]),
                           exported=pin.get("upstream_export", False), patch="plugins/elder-souls-death/" + pin["patch"]))
    monster_pins = json.loads((ROOT / "tools/fix/monsters/inputs.json").read_text())
    for pin in monster_pins["scripts"]:
        old_source = export_text(pin["pex_sha256"], out)
        patch = "tools/fix/monsters/patches/" + pin["name"] + ".patch"
        result.append(dict(group="monsters", name=pin["name"], original=pin["provider"], original_sha256=pin["pex_sha256"],
                           original_text=old_source, patched_text=module.apply_patch(old_source, (ROOT / patch).read_text()),
                           rebuilt=relative(instance / "mods/Elder Souls - Monsters Fixes/Scripts" / (pin["name"] + ".pex")),
                           exported=True, patch=patch))
    serana = json.loads((ROOT / "tools/fix/serana/inputs.json").read_text())["scripts"]
    archives = {Path(a["path"]).name.casefold(): a["path"]
                for a in release(instance, "1. Elder Souls")["archives"] if a["vfs_visible"]}
    for pin in serana:
        old_source = export_text(pin["pex_sha256"], out)
        patch = "tools/fix/serana/patches/" + pin["name"] + ".patch"
        result.append(dict(group="serana", name=pin["name"], original=archives[pin["archive"].casefold()] + "::" + pin["member"],
                           original_sha256=pin["pex_sha256"], original_text=old_source,
                           patched_text=module.apply_patch(old_source, (ROOT / patch).read_text()),
                           rebuilt=relative(instance / "mods/Elder Souls - Patches/Scripts" / (pin["name"] + ".pex")),
                           exported=True, patch=patch))
    for name in ("SQM_MenuScript", "SKI_ConfigMenu", "UDMCMMenuScript"):
        base = instance / "mods/Elder Souls - MCM Configuration/scripts"
        current = instance / "mods/Elder Souls - MCM Configuration (Elder Souls - UI)/scripts"
        result.append(dict(group="ui", name=name, original=relative(base / (name + ".pex")),
                           original_source=relative(base / "source" / (name + ".psc")),
                           patched_source=relative(current / "source" / (name + ".psc")),
                           rebuilt=relative(current / (name + ".pex")), exported=False,
                           patch="tools/recreate/es-ui/build.py"))
    return result


def run(instance, out, source_cache=None, scripts=(), staged_scripts=None):
    entries, errors = [], []
    selected = {name.casefold() for name in scripts}
    staged_scripts = {} if staged_scripts is None else staged_scripts
    for pin in pairs(instance, source_cache or out):
        name = pin["name"].casefold()
        if selected and name not in selected:
            continue
        if name in staged_scripts:
            pin = {**pin, "rebuilt": relative(staged_scripts[name])}
        try:
            original = read_input(pin["original"])
            if pin.get("original_sha256") and digest(original) != pin["original_sha256"]:
                raise ValueError("Pinned original PEX changed: " + pin["original"])
            rebuilt = read_input(pin["rebuilt"])
            original_source = pin["original_text"] if "original_text" in pin else read_input(pin["original_source"]).decode("utf-8-sig").replace("\r\n", "\n")
            patched_source = pin["patched_text"] if "patched_text" in pin else read_input(pin["patched_source"]).decode("utf-8-sig").replace("\r\n", "\n")
            rows = compare_functions(original, rebuilt, original_source, patched_source)
            before_functions, after_functions = functions(original), functions(rebuilt)
            for row in rows:
                if row["status"] in ("unchanged", "identifier_only"):
                    continue
                directory = out / "integrity-diffs" / pin["name"]
                directory.mkdir(parents=True, exist_ok=True)
                path = directory / (re.sub(r"[^A-Za-z0-9_-]", "_", row["function"]) + ".diff")
                old_lines = [json.dumps(i, sort_keys=True) + "\n" for i in body(before_functions[row["function"]], True)] if row["function"] in before_functions else []
                new_lines = [json.dumps(i, sort_keys=True) + "\n" for i in body(after_functions[row["function"]], True)] if row["function"] in after_functions else []
                path.write_text("".join(difflib.unified_diff(old_lines, new_lines, fromfile=pin["original"], tofile=pin["rebuilt"])), encoding="utf-8")
                row["instruction_diff"] = relative(path)
            entries.append({k: v for k, v in pin.items() if not k.endswith("_text")} | dict(functions=rows, original_sha256=digest(original), rebuilt_sha256=digest(rebuilt)))
        except (OSError, ValueError, AssertionError, KeyError) as exc:
            errors.append(dict(group=pin["group"], name=pin["name"], error=repr(exc)))
    findings = [dict(group=p["group"], name=p["name"], rebuilt=p["rebuilt"], **f) for p in entries for f in p["functions"] if f["status"] == "unintended_change"]
    findings.sort(key=lambda f: (not f["missing"], not f["shrank"], -sum(f["lost_opcodes"].get(op, 0) for op in ("array_create", "array_setelement")), f["name"], f["function"]))
    review_path = Path(__file__).with_name("export_integrity_reviews.json")
    reviews = json.loads(review_path.read_text(encoding="utf-8")) if review_path.is_file() else {}
    for row in findings:
        review = next((r for r in reviews.get("functions", []) if all(r[k] == row[k] for k in ("group", "name", "function", "original_sha256", "rebuilt_sha256"))), None)
        row["classification"] = review["classification"] if review else "likely_defect"
        row["evidence"] = review["evidence"] if review else "An untouched function differs from the pinned original. Review its complete instruction diff."
    report = dict(pairs=len(entries), groups=dict(Counter(p["group"] for p in entries)),
                  statuses=dict(Counter(f["status"] for p in entries for f in p["functions"])),
                  findings=findings, entries=entries, errors=errors)
    report["review_counts"] = dict(Counter(r["classification"] for r in findings))
    dump(out / "export-integrity.json", report)
    lines = ["# Exported-source rebuild integrity", "", "Regenerate with `python tools/audit/export_integrity.py` after `script_conflicts.py`.", "",
             f"Compared {len(entries)} original/rebuilt PEX pairs. Groups: {json.dumps(report['groups'], sort_keys=True)}.",
             f"Function results: {json.dumps(report['statuses'], sort_keys=True)}. Input errors: {len(errors)}.", "",
             "Source edit ranges identify intended functions. Every other changed function is retained below. Exact hashes retain operands; normalized hashes change only identifier case and temporary register names. Changed hashes are review candidates, not proof of lost behavior.", "",
             "## Unintended function changes", "", "| Group | Script | Function | Original instructions | Rebuilt instructions | Lost opcodes |", "|---|---|---|---:|---:|---|"]
    for row in findings:
        lines.append(f"| {row['group']} | {row['name']} | {row['function']} | {row['original_instructions']} | {row['rebuilt_instructions']} | {json.dumps(row['lost_opcodes'], sort_keys=True)} |")
        lines.append(f"  {row['classification']}. {row['evidence']} [Instruction diff]({Path(row['instruction_diff']).relative_to(out.relative_to(ROOT)).as_posix()}).")
    lines += ["", "## Scope", "", "Death includes both source-shipped and PEX-exported inputs. Serana and the three monster scripts use exported sources. The three UI scripts use operand-only PEX assembly edits, not exported-source recompilation; their untouched functions are checked as controls.", "",
              "The full JSON includes every function, including intentionally edited functions that shrank. This check does not prove equality inside a function the patch intentionally changed.", ""]
    (out / "export-integrity.md").write_text("\n".join(lines), encoding="utf-8")
    return report


if __name__ == "__main__":
    from tools.reconstruct.paths import MAIN
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current", type=Path, default=MAIN)
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/conflict-audit")
    parser.add_argument("--source-cache", type=Path, help="Read prior exported sources here; write reports under --out")
    parser.add_argument("--script", action="append", default=[], help="Compare only this script name; repeatable")
    parser.add_argument("--staged-script", action="append", default=[], metavar="NAME=PEX",
                        help="Compare a staged PEX instead of its installed copy; repeatable")
    args = parser.parse_args()
    args.out = args.out.resolve()
    if not args.out.is_relative_to(ROOT / ".scratch"):
        parser.error("--out must be under .scratch")
    staged = {}
    for value in args.staged_script:
        if "=" not in value:
            parser.error("--staged-script requires NAME=PEX")
        name, path = value.split("=", 1)
        staged[name.casefold()] = Path(path).resolve()
    result = run(args.current.resolve(), args.out, args.source_cache, args.script, staged)
    print(json.dumps({k: result[k] for k in ("pairs", "groups", "statuses", "errors")}))
    raise SystemExit(2 if result["errors"] else 0)
