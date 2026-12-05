"""Check every offset in src/Scan.h against the local 1.6.1170 image.

Each row names a layout constant, the function (Address Library ID) that reads it during a save, and the
instructions that must appear in that function in this order. The operands are built from the constant's
value in Scan.h, so a changed constant or a different runtime fails the row.

usage: python plugins/vm-watch/verify_layout.py    (exit 1 on any mismatch)
"""
from __future__ import annotations

from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/re"))
import addrlib  # noqa: E402

SAVE_PASS, SAVE_OBJECT, SAVE_VARIABLE, COUNT_VARIABLES = 104882, 104248, 104292, 104317
LOCK, ADD_STRING = 13663, 104677

# (constants, function, instructions in order). {name} is the constant's value in capstone's hex form;
# call:<id> is a direct call to that function.
ROWS = [
    (("kVMAttachedLock",), SAVE_PASS, ["lea rbx, [r15 + {kVMAttachedLock}]", f"call:{LOCK}", f"call:{SAVE_OBJECT}"]),
    (("kVMAttachedEntries", "kVMAttachedCapacity", "kEntrySize"), SAVE_PASS,
     ["mov r8, qword ptr [r15 + {kVMAttachedEntries}]", "mov r12d, dword ptr [r15 + {kVMAttachedCapacity}]",
      "shl r12, {log2:kEntrySize}", "add r12, r8", f"call:{SAVE_OBJECT}", "add rsi, {kEntrySize}"]),
    (("kEntryNext", "kEntryCount", "kEntryScripts"), SAVE_PASS,
     ["mov rcx, qword ptr [rsi + {kEntryNext}]", "mov ecx, dword ptr [rsi + {kEntryCount}]", "cmp ecx, 1",
      "mov r13, qword ptr [rsi + {kEntryScripts}]", "lea r13, [rsi + {kEntryScripts}]",
      "mov r8, qword ptr [r13 + r14*8]", "and r8, 0xfffffffffffffffe", f"call:{SAVE_OBJECT}",
      "cmp qword ptr [rsi + {kEntryNext}], 0"]),
    (("kVMCleanupSize", "kVMCleanupData"), SAVE_PASS,
     ["mov eax, dword ptr [r15 + {kVMCleanupSize}]", "mov rsi, qword ptr [r15 + {kVMCleanupData}]",
      "lea r14, [rsi + rax*8]", "mov rcx, qword ptr [rsi]", f"call:{SAVE_OBJECT}"]),
    (("kObjectFlags", "kObjectType", "kObjectVariables", "kVariableSize"), SAVE_OBJECT,
     ["test byte ptr [rbx + {kObjectFlags}], 1", "mov rcx, qword ptr [rbx + {kObjectType}]", f"call:{COUNT_VARIABLES}",
      "add rbx, {kObjectVariables}", f"call:{SAVE_VARIABLE}", "add rbx, {kVariableSize}", "sub rdi, 1"]),
    (("kTypeFlags", "kTypeParent"), COUNT_VARIABLES,
     ["mov edx, dword ptr [rcx + {kTypeFlags}]", "and r8d, 3", "cmp r8b, 3", "mov rcx, qword ptr [rcx + {kTypeParent}]",
      "shr edx, 8", "and edx, 0x3ff", "add eax, edx"]),
    (("kTypeName",), SAVE_VARIABLE,
     ["mov r10d, dword ptr [rcx]", "cmp r10d, 0x10", "and rbx, 0xfffffffffffffffe", "lea rdx, [rbx + {kTypeName}]",
      f"call:{ADD_STRING}"]),
]
# BSSpinLock, as the plugin's CommonLib copy takes it: owner thread at +0, count at +4.
LOCK_ROW = ["cmp dword ptr [rdi], eax", "lock inc dword ptr [rdi + 4]", "lock cmpxchg dword ptr [rdi + 4], r14d"]


def constants() -> dict[str, int]:
    text = (Path(__file__).parent / "src/Scan.h").read_text(encoding="utf-8")
    return {name: int(value, 16) for name, value in re.findall(r"inline constexpr std::size_t (k\w+) = (0x[0-9A-Fa-f]+);", text)}


def listing(image: addrlib.Image, ident: int) -> list[str]:
    start = image.ids[ident]
    end = (image.function_at(start) or (start, start + 0x100))[1]
    out = []
    for ins in image.md.disasm(image.mem[start:end], start):
        direct = ins.mnemonic == "call" and ins.operands[0].type == 2  # X86_OP_IMM
        target = image.rva_to_id.get(ins.operands[0].imm) if direct else None
        out.append(f"call:{target}" if target else f"{ins.mnemonic} {ins.op_str}".strip())
        if ins.mnemonic == "int3":
            break
    return out


def in_order(lines: list[str], wanted: list[str]) -> str | None:
    at = 0
    for want in wanted:
        try:
            at = lines.index(want, at) + 1
        except ValueError:
            return want
    return None


def main() -> int:
    values = constants()
    image = addrlib.Image(addrlib.AE_EXE, addrlib.AE_DB)
    fields = {name: (f"{value:#x}" if value > 9 else str(value)) for name, value in values.items()}
    fields.update({f"log2:{name}": str(value.bit_length() - 1) for name, value in values.items()})
    render = lambda text: re.sub(r"\{([\w:]+)\}", lambda match: fields[match.group(1)], text)
    covered, failed = set(), 0
    for names, ident, wanted in ROWS + [((), LOCK, LOCK_ROW)]:
        missing = in_order(listing(image, ident), [render(text).replace(" + 0]", "]") for text in wanted])
        covered.update(names)
        failed += missing is not None
        label = ", ".join(f"{name}={values[name]:#x}" for name in names) or "BSSpinLock owner +0, count +4"
        print(f"{'MISMATCH' if missing else 'VERIFIED'} {ident} {label}" + (f": no `{missing}` in order" if missing else ""))
    unchecked = sorted(set(values) - covered - {"kEntryHandle"})  # the key is the slot's first word by construction
    for name in unchecked:
        print(f"UNCHECKED {name}")
    return 1 if failed or unchecked else 0


if __name__ == "__main__":
    sys.exit(main())
