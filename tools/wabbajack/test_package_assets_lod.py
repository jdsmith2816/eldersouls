"""Reject unsafe LOD release payloads before 7z packaging."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import package_assets as package


class LodPayloadTests(unittest.TestCase):
    def test_bsa_limit_and_loose_asset_policy(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary)
            asset = package.Asset("Elder Souls - LOD Output", source, "host-generated")
            bsa = source / "Elder Souls LOD.bsa"
            with bsa.open("wb") as stream:
                stream.truncate(1_960_000_000)
            with self.assertRaisesRegex(ValueError, "below 1,960,000,000"):
                package.validate_lod_payload(asset, [bsa])
            with bsa.open("wb") as stream:
                stream.truncate(1_959_999_999)
            skse = source / "SKSE/Plugins/DynDOLOD_Data/test.json"
            skse.parent.mkdir(parents=True)
            skse.write_text("{}")
            package.validate_lod_payload(asset, [bsa, skse])
            for name in ("meshes/test.nif", "textures/test.dds"):
                file = source / name
                file.parent.mkdir(parents=True)
                file.write_bytes(b"loose")
                with self.assertRaisesRegex(ValueError, "into BSAs"):
                    package.validate_lod_payload(asset, [bsa, skse, file])
                package.validate_lod_payload(package.Asset("Another mod", source, "test"), [file])


if __name__ == "__main__":
    unittest.main()
