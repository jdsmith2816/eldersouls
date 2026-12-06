"""The Winter King body repair is independent of the current installed state."""
from __future__ import annotations

import hashlib
import struct
import unittest

from winter_king_body import (
    MERGE, MERGE_FORM, RACE, SOURCE, SOURCE_BODY_SHA256, SOURCE_FORM,
    add_race, addon_record, field, group, masters, races, raw_form, record, subrecords, zstr,
)

MERGE_BODY_SHA256 = "970f36cdb95895cbfacd5f8489de41c0cd65a3059da01c600aa451ec1f601890"


def canonical(path, local, expected_body, empty_group=False):
    installed = path.read_bytes()
    fields = [(tag, payload) for tag, payload in subrecords(addon_record(installed, local)[24:])
              if not (tag == b"MODL" and payload == struct.pack("<I", RACE))]
    body = b"".join(field(tag, payload) for tag, payload in fields)
    if hashlib.sha256(body).hexdigest() != expected_body:
        raise ValueError(f"Canonical addon fixture changed: {path.name}")
    header = field(b"HEDR", struct.pack("<fII", 1.7, 3 if empty_group else 2, 0x800))
    for name in masters(installed):
        header += field(b"MAST", zstr(name)) + field(b"DATA", bytes(8))
    return (record(b"TES4", 0, header) + (group(b"KYWD", b"") if empty_group else b"")
            + group(b"ARMA", record(b"ARMA", raw_form(installed, local), body)))


class WinterKingBody(unittest.TestCase):
    def test_source_and_merge_gain_only_the_armor_race(self):
        for path, local, expected in ((SOURCE, SOURCE_FORM, SOURCE_BODY_SHA256),
                                      (MERGE, MERGE_FORM, MERGE_BODY_SHA256)):
            original = canonical(path, local, expected)
            self.assertNotIn(RACE, races(original, local))
            patched = add_race(original, local)
            self.assertEqual(races(patched, local)[-1], RACE)
            self.assertEqual(add_race(patched, local), patched)
            self.assertEqual(len(patched), len(original) + 10)
            before = list(subrecords(addon_record(original, local)[24:]))
            after = list(subrecords(addon_record(patched, local)[24:]))
            self.assertEqual([item for item in after if item != (b"MODL", struct.pack("<I", RACE))], before)

    def test_additional_race_follows_models_and_precedes_sound(self):
        original = canonical(SOURCE, SOURCE_FORM, SOURCE_BODY_SHA256)
        patched = add_race(original, SOURCE_FORM)
        tags = [tag for tag, _ in subrecords(addon_record(patched, SOURCE_FORM)[24:])]
        self.assertGreater(tags.index(b"MODL"), tags.index(b"MOD3"))
        self.assertEqual(tags.index(b"MODL") + 1, tags.index(b"SNDD"))

    def test_completed_empty_group_stays_empty(self):
        original = canonical(SOURCE, SOURCE_FORM, SOURCE_BODY_SHA256, empty_group=True)
        patched = add_race(original, SOURCE_FORM)
        offset = 24 + struct.unpack_from("<I", original, 4)[0]
        self.assertEqual(patched[offset:offset + 24], original[offset:offset + 24])
        self.assertEqual(struct.unpack_from("<I", patched, offset + 4)[0], 24)
        self.assertEqual(patched[offset + 24:offset + 28], b"GRUP")
        self.assertIn(RACE, races(patched, SOURCE_FORM))


if __name__ == "__main__":
    unittest.main()
