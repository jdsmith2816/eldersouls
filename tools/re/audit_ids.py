"""Audit SE/AE Address Library pairs and patch bytes in plugin sources and shared headers.

For each RELOCATION_ID(se, ae) pair:
- consistency: one SE ID maps to one AE ID across all plugins;
- functions: the SE function's AE match (tools/re/addrlib.py) must be the AE ID;
- data: references to the SE address are matched through their functions, and the AE
  references at the same position must land on the AE ID.
For each `RELOCATION_ID(se, ae), seOff, aeOff, {se bytes}, {ae bytes}` table row, the bytes
must be present at both addresses in the local executables. A call-site table must hit
one target pair and list every direct call or jump to it.
A `RELOCATION_ID(se, ae), seSlot, aeSlot` vtable row must identify a CommonLib
vtable pair whose slots point to matched functions on both runtimes.

Verdicts are VERIFIED, MISMATCH or INCONCLUSIVE; exit status 1 on any MISMATCH.
Usage: python tools/re/audit_ids.py [plugin-dir ...]
"""

from __future__ import annotations

import re
import struct
import sys
from collections import defaultdict
from pathlib import Path

import capstone
import numpy as np

import addrlib

PLUGINS = addrlib.ROOT / "plugins"
INT = r"(0x[0-9A-Fa-f]+|\d+)"
PAIR = re.compile(rf"RELOCATION_ID\(\s*(\d+)\s*,\s*(\d+)\s*\)|RelocationID\(\s*(\d+)\s*,\s*(\d+)\s*\)")
PAIR_OFFSET = re.compile(rf"RELOCATION_ID\(\s*(\d+)\s*,\s*(\d+)\s*\)\s*,\s*REL::Relocate\(\s*{INT}\s*,\s*{INT}\s*\)")
BYTES_ROW = re.compile(
    rf"RELOCATION_ID\(\s*(\d+)\s*,\s*(\d+)\s*\)\s*,\s*{INT}\s*,\s*{INT}\s*,\s*\{{([^}}]*)\}}\s*,\s*\{{([^}}]*)\}}")
CALL_ROW = re.compile(rf"RELOCATION_ID\(\s*(\d+)\s*,\s*(\d+)\s*\)\s*,\s*{INT}\s*,\s*{INT}\s*,\s*(0xE8|0xE9)\s*\}}")
VTABLE_ROW = re.compile(rf"RELOCATION_ID\(\s*(\d+)\s*,\s*(\d+)\s*\)\s*,\s*{INT}\s*,\s*{INT}\s*\}}")
AE_ID = re.compile(r"\bREL::ID\s*[\(\{]\s*(\d+)\s*[\)\}]")
AE_CALL = re.compile(r"//\s*es-audit:\s*ae-only\s+(\d+)\s*\+\s*(0x[0-9A-Fa-f]+|\d+)\s+calls\s+(\d+)\s*$", re.MULTILINE)
MAX_REFS = 8


def branch_target(img: addrlib.Image, site: int, opcode: int) -> int | None:
    if img.mem[site] != opcode:
        return None
    return site + 5 + struct.unpack_from("<i", img.mem, site + 1)[0]


def parse_bytes(text: str) -> bytes:
    return bytes(int(t, 0) for t in text.replace(" ", "").split(",") if t)


def rip_targets(img: addrlib.Image, func: tuple[int, int]) -> list[int]:
    out = []
    for ins in img.md.disasm(img.mem[func[0]:func[1]], func[0]):
        for op in ins.operands:
            if op.type == capstone.x86.X86_OP_MEM and op.mem.base == capstone.x86.X86_REG_RIP:
                out.append(ins.address + ins.size + op.mem.disp)
    return out


def referencing_functions(img: addrlib.Image, target: int) -> list[tuple[int, int]]:
    arr = np.frombuffer(img.mem, dtype=np.uint8)
    n = len(arr) - 4
    disp = (arr[:n].astype(np.int64) | arr[1:n + 1].astype(np.int64) << 8
            | arr[2:n + 2].astype(np.int64) << 16 | arr[3:n + 3].astype(np.int64) << 24)
    disp = np.where(disp >= 1 << 31, disp - (1 << 32), disp)
    pos = np.arange(n, dtype=np.int64)
    funcs: dict[int, tuple[int, int]] = {}
    for imm_size in (0, 1, 2, 4):
        for p in np.nonzero(pos + 4 + imm_size + disp == target)[0].tolist():
            f = img.function_at(p)
            if f and f[0] not in funcs and target in rip_targets(img, f):
                funcs[f[0]] = f
    return list(funcs.values())


def check_data(se: addrlib.Image, ae: addrlib.Image, se_rva: int, ae_rva: int) -> tuple[str, str]:
    votes: dict[int, int] = defaultdict(int)
    for f in referencing_functions(se, se_rva)[:MAX_REFS]:
        found = addrlib.match_function(se, ae, f[0])
        af = ae.function_at(found[0]) if found else None
        if af is None:
            continue
        st, at = rip_targets(se, f), rip_targets(ae, af)
        if len(st) != len(at):
            continue
        for i, t in enumerate(st):
            if t == se_rva:
                votes[at[i]] += 1
    if not votes:
        return "INCONCLUSIVE", "no matched references"
    best = max(votes, key=votes.get)
    detail = ", ".join(f"AE {t:#x}x{n}" for t, n in sorted(votes.items(), key=lambda kv: -kv[1]))
    return ("VERIFIED" if best == ae_rva and len(votes) == 1 else "MISMATCH"), detail


def check_pair(se: addrlib.Image, ae: addrlib.Image, se_id: int, ae_id: int, se_off: int, ae_off: int) -> tuple[str, str]:
    se_rva, ae_rva = se.ids.get(se_id), ae.ids.get(ae_id)
    if se_rva is None or ae_rva is None:
        return "MISMATCH", f"missing from database (SE {se_rva}, AE {ae_rva})"
    if se_id in addrlib.vtable_ids():
        ok = addrlib.vtable_ids()[se_id] == ae_id and se_off == ae_off
        return ("VERIFIED" if ok else "MISMATCH"), "CommonLib vtable pair"
    se_rva, ae_rva = se_rva + se_off, ae_rva + ae_off
    if not any(lo <= se_rva < hi for lo, hi in se.code):
        return check_data(se, ae, se_rva, ae_rva)
    if se.function_at(se_rva) and se_rva not in se.starts:
        return "INCONCLUSIVE", "address inside a function; covered only by a bytes row"
    # Leaf functions have no unwind entry, so code outside every function is still a start.
    found = addrlib.match_function(se, ae, se_rva)
    if found is not None:
        verdict = "VERIFIED" if found[0] == ae_rva else "MISMATCH"
        return verdict, f"function match AE {found[0]:#x} via {found[1]}"
    if se_rva in se.starts:
        score = addrlib.similarity(se, ae, se_rva, ae_rva)
        if score >= addrlib.MIN_SIMILARITY:
            return "VERIFIED", f"claimed pair, whole-function similarity {score:.2f}"
        return "INCONCLUSIVE", f"no unique AE match; claimed pair similarity {score:.2f}"
    if se.signature(se_rva, operands=False) == ae.signature(ae_rva, operands=False):
        return "VERIFIED", "claimed pair, leaf code identical in mnemonics"
    return "INCONCLUSIVE", "leaf code differs"

def ae_only_calls(text: str) -> tuple[list[tuple[int, int, int]], list[str]]:
    calls = [(int(m[1]), int(m[2], 0), int(m[3])) for m in AE_CALL.finditer(text)]
    covered = {identifier for source, _, target in calls for identifier in (source, target)}
    declared = {int(m[1]) for m in AE_ID.finditer(text)}
    errors = [f"unannotated AE-only ID {identifier}" for identifier in sorted(declared - covered)]
    errors += [f"annotation names undeclared AE-only ID {identifier}" for identifier in sorted(covered - declared)]
    if text.count("es-audit: ae-only") != len(calls):
        errors.append("malformed AE-only call annotation")
    return calls, errors


def check_ae_call(ae, source: int, offset: int, target: int) -> tuple[bool, str]:
    if source not in ae.ids or target not in ae.ids:
        return False, "missing AE ID"
    site = ae.ids[source] + offset
    if site < 0 or site + 5 > len(ae.mem):
        return False, "call is outside the image"
    actual = branch_target(ae, site, 0xE8)
    return actual == ae.ids[target], f"AE {source}+{offset:#x} calls {target}; target={actual and hex(actual)}"


def self_test() -> int:
    import contextlib
    import io
    import tempfile
    from types import SimpleNamespace
    memory = bytearray(32)
    memory[0] = 0xE8
    struct.pack_into("<i", memory, 1, 11)
    image = SimpleNamespace(ids={1: 0, 2: 16, 3: 24}, mem=memory)
    assert check_ae_call(image, 1, 0, 2)[0]
    assert not check_ae_call(image, 1, 0, 3)[0]
    assert not check_ae_call(image, 1, 1, 2)[0]
    assert not check_ae_call(image, 1, 32, 2)[0]
    assert not check_ae_call(image, 1, 0, 4)[0]
    source = "REL::ID(1); REL::ID(2); // es-audit: ae-only 1+0x0 calls 2"
    assert ae_only_calls(source) == ([(1, 0, 2)], [])
    assert ae_only_calls("REL::ID(1)")[1] == ["unannotated AE-only ID 1"]
    assert ae_only_calls(source + "\nREL::ID(3)")[1] == ["unannotated AE-only ID 3"]
    assert ae_only_calls("// es-audit: ae-only 1+0 calls 2")[1]
    assert ae_only_calls("REL::ID(1); // es-audit: ae-only invalid")[1]
    with tempfile.TemporaryDirectory() as directory:
        plugins = Path(directory)
        selected = plugins / "selected"
        (selected / "src").mkdir(parents=True)
        common = plugins / "common"
        for folder, identifier in (("include", 4294967294), ("src", 4294967293)):
            source = common / folder / "Invalid.h"
            source.parent.mkdir(parents=True)
            source.write_text(f"RELOCATION_ID({identifier}, {identifier});", encoding="utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = main([str(selected)], plugins)
        assert result == 1, output.getvalue()
        for identifier in (4294967294, 4294967293):
            assert f"MISMATCH     {identifier} -> {identifier}  [common]  missing from database" in output.getvalue(), output.getvalue()
    print("Address Library audit self-test passed")
    return 0



def main(argv: list[str], plugins: Path = PLUGINS) -> int:
    if argv == ["--self-test"]:
        return self_test()
    dirs = {Path(a).resolve() for a in argv} or {p.resolve() for p in plugins.iterdir() if (p / "src").is_dir()}
    common = (plugins / "common").resolve()
    dirs.add(common)
    pairs: dict[tuple[int, int, int, int], set[str]] = defaultdict(set)
    rows: list[tuple[str, int, int, int, int, bytes, bytes]] = []
    calls: list[tuple[str, int, int, int, int, int]] = []
    vtables: list[tuple[str, int, int, int, int]] = []
    ae_calls: list[tuple[str, int, int, int]] = []
    ae_errors: list[tuple[str, str]] = []
    for d in sorted(dirs):
        sources = list((d / "src").rglob("*"))
        if d == common:
            sources.extend((d / "include").rglob("*"))
        for src in sorted(sources):
            if src.suffix not in (".cpp", ".h", ".hpp"):
                continue
            text = src.read_text(encoding="utf-8", errors="replace")
            annotated, errors = ae_only_calls(text)
            ae_calls.extend((f"{d.name}/{src.name}", *call) for call in annotated)
            ae_errors.extend((f"{d.name}/{src.name}", error) for error in errors)
            offset_spans = set()
            for m in PAIR_OFFSET.finditer(text):
                pairs[(int(m[1]), int(m[2]), int(m[3], 0), int(m[4], 0))].add(d.name)
                offset_spans.add(m.start())
            for m in PAIR.finditer(text):
                if m.start() not in offset_spans:
                    se_id, ae_id = (m[1], m[2]) if m[1] else (m[3], m[4])
                    pairs[(int(se_id), int(ae_id), 0, 0)].add(d.name)
            for m in BYTES_ROW.finditer(text):
                rows.append((f"{d.name}/{src.name}:{text.count(chr(10), 0, m.start()) + 1}",
                             int(m[1]), int(m[2]), int(m[3], 0), int(m[4], 0), parse_bytes(m[5]), parse_bytes(m[6])))
            for m in CALL_ROW.finditer(text):
                calls.append((f"{d.name}/{src.name}:{text.count(chr(10), 0, m.start()) + 1}",
                              int(m[1]), int(m[2]), int(m[3], 0), int(m[4], 0), int(m[5], 0)))
            for m in VTABLE_ROW.finditer(text):
                vtables.append((f"{d.name}/{src.name}:{text.count(chr(10), 0, m.start()) + 1}",
                                int(m[1]), int(m[2]), int(m[3], 0), int(m[4], 0)))

    se = addrlib.Image(addrlib.SE_EXE, addrlib.SE_DB)
    ae = addrlib.Image(addrlib.AE_EXE, addrlib.AE_DB)
    mismatches = len(ae_errors)
    for where, error in ae_errors:
        print(f"MISMATCH     {where}: {error}")
    for where, source, offset, target in ae_calls:
        ok, detail = check_ae_call(ae, source, offset, target)
        mismatches += not ok
        print(f"{'VERIFIED' if ok else 'MISMATCH':<12} AE-only call {where}: {detail}")

    by_se: dict[tuple[int, int], set[tuple[int, int]]] = defaultdict(set)
    for se_id, ae_id, so, ao in pairs:
        by_se[(se_id, so)].add((ae_id, ao))
    for (se_id, so), targets in sorted(by_se.items()):
        if len(targets) > 1:
            mismatches += 1
            print(f"MISMATCH  SE {se_id}+{so:#x} maps to several AE IDs: {sorted(targets)}")

    for (se_id, ae_id, so, ao), owners in sorted(pairs.items()):
        verdict, detail = check_pair(se, ae, se_id, ae_id, so, ao)
        mismatches += verdict == "MISMATCH"
        off = f" (+{so:#x}/+{ao:#x})" if so or ao else ""
        print(f"{verdict:<12} {se_id} -> {ae_id}{off}  [{', '.join(sorted(owners))}]  {detail}", flush=True)

    for where, se_id, ae_id, so, ao, sb, ab in rows:
        got_se = bytes(se.mem[se.ids[se_id] + so:se.ids[se_id] + so + len(sb)])
        got_ae = bytes(ae.mem[ae.ids[ae_id] + ao:ae.ids[ae_id] + ao + len(ab)])
        ok = got_se == sb and got_ae == ab
        mismatches += not ok
        print(f"{'VERIFIED' if ok else 'MISMATCH':<12} bytes {where}  SE {se_id}+{so:#x}"
              f"{'' if got_se == sb else f' got {got_se.hex()}'}  AE {ae_id}+{ao:#x}{'' if got_ae == ab else f' got {got_ae.hex()}'}")

    for where, se_id, ae_id, ss, ats in vtables:
        if se_id not in se.ids or ae_id not in ae.ids:
            mismatches += 1
            print(f"MISMATCH     vtable {where}: missing ID")
            continue
        st = struct.unpack_from("<Q", se.mem, se.ids[se_id] + ss * 8)[0] - se.base
        at = struct.unpack_from("<Q", ae.mem, ae.ids[ae_id] + ats * 8)[0] - ae.base
        found = addrlib.match_function(se, ae, st)
        ok = (addrlib.vtable_ids().get(se_id) == ae_id and
              found is not None and found[0] == at)
        mismatches += not ok
        print(f"{'VERIFIED' if ok else 'MISMATCH':<12} vtable {where}  SE {se_id}[{ss:#x}] -> {st:#x}"
              f"  AE {ae_id}[{ats:#x}] -> {at:#x}"
              f"  {found[1] if found else 'no matched function'}")

    per_target: dict[tuple[int | None, int | None], int] = defaultdict(int)
    for where, se_id, ae_id, so, ao, op in calls:
        st = branch_target(se, se.ids[se_id] + so, op)
        at = branch_target(ae, ae.ids[ae_id] + ao, op)
        ok = st is not None and at is not None and (se.rva_to_id.get(st), ae.rva_to_id.get(at), 0, 0) in pairs
        mismatches += not ok
        per_target[(st, at)] += 1
        print(f"{'VERIFIED' if ok else 'MISMATCH':<12} call {where}  SE {se_id}+{so:#x} -> {st and hex(st)}"
              f"  AE {ae_id}+{ao:#x} -> {at and hex(at)}")
    for (st, at), listed in per_target.items():
        if st is None or at is None:
            continue
        se_all, ae_all = len(se.call_sites.get(st, [])), len(ae.call_sites.get(at, []))
        ok = se_all == ae_all == listed
        mismatches += not ok
        print(f"{'VERIFIED' if ok else 'MISMATCH':<12} call sites of SE {st:#x} / AE {at:#x}: "
              f"listed {listed}, SE has {se_all}, AE has {ae_all}")

    print(f"\n{len(pairs)} pairs, {len(rows)} byte rows, {len(calls)} call rows, "
          f"{len(vtables)} vtable rows, {len(ae_calls)} AE-only call rows, {mismatches} mismatches")
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
