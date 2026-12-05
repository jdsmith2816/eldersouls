"""The Disarm patch changes only the aimed spell's effect id."""
from __future__ import annotations

import struct
import unittest

from dragon_disarm import BODY_SHA256, NEW_EFFECT, OLD_EFFECT, OUT, PLUGIN, SPELL_FORM, build, retarget, sha256, spell_body, SOURCE, subrecords


class DragonDisarm(unittest.TestCase):
    def test_only_the_effect_id_changes(self):
        original = spell_body(SOURCE)
        self.assertEqual(sha256(original), BODY_SHA256)
        patched = retarget(original)
        old = [payload for tag, payload in subrecords(original) if tag == b"EFID"]
        new = [payload for tag, payload in subrecords(patched) if tag == b"EFID"]
        self.assertEqual(old, [struct.pack("<I", OLD_EFFECT)])
        self.assertEqual(new, [struct.pack("<I", NEW_EFFECT)])
        self.assertEqual(patched.replace(struct.pack("<I", NEW_EFFECT), struct.pack("<I", OLD_EFFECT), 1), original)

    def test_light_override_keeps_the_author_form(self):
        report = build()
        self.assertEqual(report["effect"], "Skyrim.esm:016CF3")
        data = (OUT / PLUGIN).read_bytes()
        self.assertTrue(struct.unpack_from("<I", data, 8)[0] & 0x200)
        self.assertIn(struct.pack("<I", SPELL_FORM), data)


if __name__ == "__main__":
    unittest.main()
