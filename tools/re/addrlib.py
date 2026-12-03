"""Map Skyrim SE (1.5.97) Address Library IDs to AE (1.6.1170) IDs by matching function code.

Inputs are local and never committed: local copies of both executables and the 1.6.1170
Address Library database; the 1.5.97 database comes from the MO2 instance. Set ES_SE_EXE,
ES_AE_EXE, ES_SE_DB, ES_AE_DB to choose other files.

Usage:
    python tools/re/addrlib.py 33743 15821+0x110A ...
Each argument is an SE ID with an optional +offset. Output: SE ID, SE RVA, AE ID, AE RVA, match kind.
"""

from __future__ import annotations

import bisect
import difflib
import functools
import os
import re
import struct
import sys
from functools import cached_property
from pathlib import Path

import capstone
import numpy as np
import pefile

ROOT = Path(__file__).resolve().parents[2]
SCRATCH = ROOT / ".scratch" / "re"
SE_EXE = Path(os.environ.get("ES_SE_EXE", SCRATCH / "simple-lockon" / "SkyrimSE.local.exe"))
AE_EXE = Path(os.environ.get("ES_AE_EXE", SCRATCH / "runtime1170" / "SkyrimSE_1170.local.exe"))
SE_DB = Path(os.environ.get("ES_SE_DB", ROOT / "MO2" / "mods" / "Address Library for SKSE Plugins" / "SKSE" / "Plugins" / "version-1-5-97-0.bin"))
AE_DB = Path(os.environ.get("ES_AE_DB", SCRATCH / "runtime1170" / "versionlib-1-6-1170-0.bin"))

SIG_INSNS = 24


def load_db(path: Path) -> dict[int, int]:
    """Decode meh321's delta-compressed Address Library file (formats 1 and 2) into {id: rva}."""
    b = path.read_bytes()
    p = 0

    def rd(fmt: str):
        nonlocal p
        v = struct.unpack_from(fmt, b, p)
        p += struct.calcsize(fmt)
        return v[0] if len(v) == 1 else v

    rd("<i")
    rd("<4i")
    name_len = rd("<i")
    p += name_len
    psize = rd("<i")
    count = rd("<i")
    out: dict[int, int] = {}
    pid = poff = 0
    for _ in range(count):
        t = b[p]
        p += 1
        lo, hi = t & 0xF, t >> 4
        q1 = {
            0: lambda: rd("<Q"), 1: lambda: pid + 1, 2: lambda: pid + rd("<B"), 3: lambda: pid - rd("<B"),
            4: lambda: pid + rd("<H"), 5: lambda: pid - rd("<H"), 6: lambda: rd("<H"), 7: lambda: rd("<I"),
        }[lo]()
        base = poff // psize if hi & 8 else poff
        q2 = {
            0: lambda: rd("<Q"), 1: lambda: base + 1, 2: lambda: base + rd("<B"), 3: lambda: base - rd("<B"),
            4: lambda: base + rd("<H"), 5: lambda: base - rd("<H"), 6: lambda: rd("<H"), 7: lambda: rd("<I"),
        }[hi & 7]()
        if hi & 8:
            q2 *= psize
        out[q1] = q2
        pid, poff = q1, q2
    return out


class Image:
    def __init__(self, exe: Path, db: Path):
        pe = pefile.PE(str(exe), fast_load=True)
        pe.parse_data_directories([pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_EXCEPTION"]])
        self.mem = pe.get_memory_mapped_image()
        self.base = pe.OPTIONAL_HEADER.ImageBase
        self.code = [(s.VirtualAddress, s.VirtualAddress + s.Misc_VirtualSize)
                     for s in pe.sections if s.Characteristics & pefile.SECTION_CHARACTERISTICS["IMAGE_SCN_MEM_EXECUTE"]]
        self.funcs = sorted({(e.struct.BeginAddress, e.struct.EndAddress) for e in pe.DIRECTORY_ENTRY_EXCEPTION})
        self.starts = [f[0] for f in self.funcs]
        self.ids = load_db(db)
        self.rva_to_id = {rva: i for i, rva in self.ids.items()}
        self.md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
        self.md.detail = True

    def function_at(self, rva: int) -> tuple[int, int] | None:
        i = bisect.bisect_right(self.starts, rva) - 1
        if i >= 0 and self.funcs[i][0] <= rva < self.funcs[i][1]:
            return self.funcs[i]
        return None

    def signature(self, rva: int, n: int = SIG_INSNS, operands: bool = True) -> tuple[str, ...]:
        """Instruction stream with branch targets and RIP-relative displacements masked.

        operands=False keeps mnemonics only, which survives register-allocation changes."""
        out = []
        for ins in self.md.disasm(self.mem[rva:rva + 16 * n], rva):
            if not operands or ins.group(capstone.CS_GRP_JUMP) or ins.group(capstone.CS_GRP_CALL):
                out.append(ins.mnemonic)
            elif "rip" in ins.op_str:
                out.append(ins.mnemonic + " " + ins.op_str.split("[")[0] + "[rip]")
            else:
                out.append(ins.mnemonic + " " + ins.op_str)
            if len(out) == n or ins.mnemonic in ("ret", "int3"):
                break
        return tuple(out)

    def _index(self, operands: bool) -> dict[tuple[str, ...], list[int]]:
        idx: dict[tuple[str, ...], list[int]] = {}
        for start, _ in self.funcs:
            idx.setdefault(self.signature(start, operands=operands), []).append(start)
        return idx

    @cached_property
    def exact_index(self) -> dict[tuple[str, ...], list[int]]:
        return self._index(True)

    @cached_property
    def mnemonic_index(self) -> dict[tuple[str, ...], list[int]]:
        return self._index(False)

    @cached_property
    def call_sites(self) -> dict[int, list[int]]:
        """Function start -> raw E8/E9 sites whose rel32 lands on it (unverified candidates)."""
        arr = np.frombuffer(self.mem, dtype=np.uint8)
        op = np.nonzero((arr == 0xE8) | (arr == 0xE9))[0]
        op = op[op < len(arr) - 5]
        rel = (arr[op + 1].astype(np.int64) | arr[op + 2].astype(np.int64) << 8
               | arr[op + 3].astype(np.int64) << 16 | arr[op + 4].astype(np.int64) << 24)
        rel = np.where(rel >= 1 << 31, rel - (1 << 32), rel)
        tgt = op + 5 + rel
        keep = np.isin(tgt, np.asarray(self.starts, dtype=np.int64))
        sites: dict[int, list[int]] = {}
        for s, t in zip(op[keep].tolist(), tgt[keep].tolist()):
            sites.setdefault(t, []).append(s)
        return sites

    def calls_in(self, func: tuple[int, int]) -> list[tuple[int, int]]:
        """(site, target) for every direct call or jmp to another function, in address order."""
        out = []
        for ins in self.md.disasm(self.mem[func[0]:func[1]], func[0]):
            if ins.mnemonic in ("call", "jmp") and ins.operands and ins.operands[0].type == capstone.x86.X86_OP_IMM:
                t = ins.operands[0].imm
                if not func[0] <= t < func[1]:
                    out.append((ins.address, t))
        return out


MIN_SIMILARITY = 0.9
VTABLE_HEADER = ROOT / "plugins" / "extern" / "CommonLibSSE-NG" / "include" / "RE" / "Offsets_VTABLE.h"


@functools.cache
def vtable_ids() -> dict[int, int]:
    text = VTABLE_HEADER.read_text(encoding="utf-8")
    return {int(s): int(a) for s, a in re.findall(r"VariantID\((\d+), (\d+), 0x", text) if int(s) and int(a)}


def match_vtable(se: Image, ae: Image, start: int) -> int | None:
    """AE function in the same slot of the same vtable, when every SE vtable slot holding
    `start` agrees."""
    se_vtables = {se.ids[s]: a for s, a in vtable_ids().items() if s in se.ids and a in ae.ids}
    qwords = np.frombuffer(se.mem[:len(se.mem) // 8 * 8], dtype=np.uint64)
    answers = set()
    for hit in (np.nonzero(qwords == se.base + start)[0] * 8).tolist():
        vt = next((hit - 8 * k for k in range(0x400) if hit - 8 * k in se_vtables), None)
        if vt is None:
            continue
        slot = ae.ids[se_vtables[vt]] + (hit - vt)
        answers.add(struct.unpack_from("<Q", ae.mem, slot)[0] - ae.base)
    return answers.pop() if len(answers) == 1 else None


def similarity(se: Image, ae: Image, se_start: int, ae_start: int) -> float:
    """Mnemonic similarity of the two whole functions, plus equal direct-call counts.

    A 24-instruction prologue can match an unrelated function; the whole body rarely does."""
    sf, af = se.function_at(se_start), ae.function_at(ae_start)
    if sf is None or af is None or len(se.calls_in(sf)) != len(ae.calls_in(af)):
        return 0.0
    a = [i.mnemonic for i in se.md.disasm(se.mem[sf[0]:sf[1]], sf[0])]
    b = [i.mnemonic for i in ae.md.disasm(ae.mem[af[0]:af[1]], af[0])]
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def match_function(se: Image, ae: Image, start: int, depth: int = 2) -> tuple[int, str] | None:
    hits = ae.exact_index.get(se.signature(start), [])
    if len(hits) == 1:
        return hits[0], "exact"
    hits = ae.mnemonic_index.get(se.signature(start, operands=False), [])
    if len(hits) == 1 and (score := similarity(se, ae, start, hits[0])) >= MIN_SIMILARITY:
        return hits[0], f"mnemonic ({score:.2f})"
    if (t := match_vtable(se, ae, start)) is not None:
        return t, f"vtable slot ({similarity(se, ae, start, t):.2f})"
    if depth == 0:
        return None
    votes: dict[int, int] = {}
    for site in se.call_sites.get(start, []):
        caller = se.function_at(site)
        if caller is None:
            continue
        se_calls = se.calls_in(caller)
        ordinals = [i for i, (s, _) in enumerate(se_calls) if s == site]
        if not ordinals:
            continue
        found = match_function(se, ae, caller[0], depth - 1)
        if found is None:
            continue
        ae_func = ae.function_at(found[0])
        ae_calls = ae.calls_in(ae_func) if ae_func else []
        if len(ae_calls) != len(se_calls):
            continue
        t = ae_calls[ordinals[0]][1]
        votes[t] = votes.get(t, 0) + 1
    if len(votes) == 1:
        (t, n), = votes.items()
        return t, f"call graph ({n} caller{'s' if n > 1 else ''}, {similarity(se, ae, start, t):.2f})"
    return None


def resolve(se: Image, ae: Image, se_id: int, offset: int = 0) -> str:
    rva = se.ids.get(se_id)
    if rva is None:
        return f"{se_id}: not in SE database"
    if se_id in vtable_ids():
        ae_id = vtable_ids()[se_id]
        if ae_id not in ae.ids:
            return f"{se_id}: vtable AE ID {ae_id} is missing"
        return (f"{se_id}+{offset:#x} (SE vtable {rva + offset:#x}) -> "
                f"AE ID {ae_id}+{offset:#x} (AE {ae.ids[ae_id] + offset:#x}) via CommonLib vtable pair")
    func = se.function_at(rva)
    if func is None:
        return f"{se_id} (SE {rva:#x}): not inside a known function"
    inner = rva - func[0] + offset
    found = match_function(se, ae, func[0])
    if found is None:
        return f"{se_id}+{offset:#x} (SE {rva + offset:#x}): no unique AE match; needs manual work"
    ae_start, method = found
    ae_func = ae.function_at(ae_start)
    ae_id = ae.rva_to_id.get(ae_start)
    se_len, ae_len = func[1] - func[0], ae_func[1] - ae_func[0]
    note = "" if se_len == ae_len else f"; size SE {se_len:#x} / AE {ae_len:#x}, recheck inner offset"
    where = f"function SE {func[0]:#x} +{inner:#x}" if inner else f"SE {func[0]:#x}"
    return (f"{se_id}+{offset:#x} ({where}) -> AE ID {ae_id} (AE {ae_start:#x}"
            f"{f' +{inner:#x}' if inner else ''}) via {method}{note}")


def main(argv: list[str]) -> None:
    se = Image(SE_EXE, SE_DB)
    ae = Image(AE_EXE, AE_DB)
    for arg in argv:
        sid, _, off = arg.partition("+")
        print(resolve(se, ae, int(sid, 0), int(off, 0) if off else 0), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
