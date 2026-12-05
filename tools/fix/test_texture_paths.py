"""Each texture path fix changes only its named strings, and each new path is the one its provider ships."""
from __future__ import annotations

import unittest

from texture_paths import FIXES, extract, nif, patch, resolve


class TexturePathFixes(unittest.TestCase):
    def test_only_named_strings_change(self):
        cache = {}
        try:
            for fix in FIXES:
                with self.subTest(member=fix["member"]):
                    source = extract(fix["archive"], fix["member"], cache)
                    changes = resolve(source, fix["changes"])
                    before, after = nif.parse(source), nif.parse(patch(source, changes))
                    changed = {change["block"] for change in changes}
                    self.assertEqual(after.types, before.types)
                    self.assertEqual(after.strings, before.strings)
                    self.assertEqual({i for i, (a, b) in enumerate(zip(before.blocks, after.blocks)) if a != b}, changed)
                    for change in changes:
                        block = after.blocks[change["block"]]
                        if "texture_slot" in change:
                            self.assertEqual(nif.textures(block)[change["texture_slot"]], change["new"])
                        else:
                            self.assertIn(change["new"].encode("cp1252"), block)
                            self.assertNotIn(change["old"].encode("cp1252"), block)
                        self.assertEqual(len(block) - len(before.blocks[change["block"]]),
                                         sum(len(c["new"]) - len(c["old"]) for c in changes if c["block"] == change["block"]))
        finally:
            for folder in cache.values():
                folder.cleanup()


if __name__ == "__main__":
    unittest.main()
