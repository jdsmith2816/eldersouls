"""Check the aspect-scale patch against the audited local Skyrim image."""
from pathlib import Path
import re
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/re"))
import addrlib


class LogoScaleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image = addrlib.Image(addrlib.AE_EXE, addrlib.AE_DB)
        source = (ROOT / "plugins/elder-souls-ui/src/MenuDiorama.cpp").read_text()
        relocation = re.search(r"logoScale\{ REL::RelocationID\((\d+), (\d+)\), (0x[\dA-F]+) \}", source)
        cls.setup = cls.image.ids[int(relocation[2])]
        cls.site = cls.image.ids[int(relocation[2])] + int(relocation[3], 16)
        expected = re.search(r"logoScaleBytes\{ ([^}]+) \}", source)
        cls.expected = bytes(int(x.strip(), 0) for x in expected[1].split(","))
        offset = re.search(r"logoOffset\{ REL::RelocationID\((\d+), (\d+)\), (0x[\dA-F]+) \}", source)
        cls.offset_site = cls.image.ids[int(offset[2])] + int(offset[3], 16)
        offset_bytes = re.search(r"logoOffsetBytes\{ ([^}]+) \}", source)
        cls.offset_expected = bytes(int(x.strip(), 0) for x in offset_bytes[1].split(","))
        cls.instructions = list(cls.image.md.disasm(cls.image.mem[cls.site - 10:cls.site + 11], cls.site - 10))

    def test_expected_multiply_matches_image(self):
        self.assertEqual(self.image.mem[self.site:self.site + len(self.expected)], self.expected)
        multiply = self.instructions[2]
        self.assertEqual((multiply.mnemonic, multiply.op_str, multiply.size), ("mulss", "xmm6, xmm7", 4))

    def test_stock_branch_skips_patch_at_reference_and_narrower(self):
        compare, branch = self.instructions[:2]
        self.assertEqual((compare.mnemonic, compare.op_str.split(",")[0]), ("comiss", "xmm8"))
        reference_address = compare.address + compare.size + compare.operands[1].mem.disp
        reference = struct.unpack_from("<f", self.image.mem, reference_address)[0]
        self.assertEqual(reference, struct.unpack("<f", struct.pack("<f", 16 / 9))[0])
        self.assertEqual(branch.mnemonic, "jbe")
        self.assertEqual(branch.operands[0].imm, self.site + len(self.expected))

    def test_factor_is_reference_aspect_divided_by_render_aspect(self):
        factor = list(self.image.md.disasm(self.image.mem[self.setup + 0xA7:self.setup + 0xB4], self.setup + 0xA7))
        load, divide = factor
        self.assertEqual((load.mnemonic, load.op_str.split(",")[0]), ("movss", "xmm7"))
        constant = load.address + load.size + load.operands[1].mem.disp
        self.assertEqual(struct.unpack_from("<f", self.image.mem, constant)[0],
                         struct.unpack("<f", struct.pack("<f", 16 / 9))[0])
        self.assertEqual((divide.mnemonic, divide.op_str), ("divss", "xmm7, xmm8"))

    def test_patch_preserves_following_abs_operation(self):
        absolute = self.instructions[3]
        self.assertEqual((absolute.address, absolute.mnemonic, absolute.op_str.split(",")[0]),
                         (self.site + 4, "andps", "xmm6"))
        mask_address = absolute.address + absolute.size + absolute.operands[1].mem.disp
        self.assertEqual(struct.unpack_from("<I", self.image.mem, mask_address)[0], 0x7FFFFFFF)

    def test_offset_branch_skips_only_the_three_offset_multiplies(self):
        self.assertEqual(self.image.mem[self.offset_site:self.offset_site + 2], self.offset_expected)
        instructions = list(self.image.md.disasm(self.image.mem[self.offset_site - 8:self.offset_site + 45], self.offset_site - 8))
        compare, branch, *body = instructions
        self.assertEqual((compare.mnemonic, compare.op_str.split(",")[0]), ("comiss", "xmm8"))
        self.assertEqual((branch.mnemonic, branch.operands[0].imm), ("jbe", self.setup + 0xE9))
        self.assertEqual([(i.mnemonic, i.op_str) for i in body], [
            ("movaps", "xmm0, xmm7"), ("mulss", "xmm0, dword ptr [r9]"), ("movss", "dword ptr [r9], xmm0"),
            ("movaps", "xmm1, xmm7"), ("mulss", "xmm1, dword ptr [r9 + 4]"), ("movss", "dword ptr [r9 + 4], xmm1"),
            ("movaps", "xmm0, xmm7"), ("mulss", "xmm0, dword ptr [r9 + 8]"), ("movss", "dword ptr [r9 + 8], xmm0"),
        ])
        patched = list(self.image.md.disasm(b"\xEB" + self.offset_expected[1:], self.offset_site))
        self.assertEqual((patched[0].mnemonic, patched[0].operands[0].imm), ("jmp", self.setup + 0xE9))

    def test_mist_post_display_slot_matches_audited_function(self):
        table = self.image.ids[215848]
        target = struct.unpack_from("<Q", self.image.mem, table + 6 * 8)[0]
        self.assertEqual(target, 0x140000000 + self.image.ids[52308])


if __name__ == "__main__":
    unittest.main()
