"""Reject unsafe LOD release payloads before 7z packaging."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import package_assets as package


class LodPayloadTests(unittest.TestCase):
    def test_bsa_limit_and_loose_asset_policy(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(package, "ROOT", Path(temporary)):
            source = Path(temporary)
            manifest = source / "tools/upgrade/lod_loose_overrides.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({"schema": 1, "files": {}}))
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

    def test_only_complete_hash_pinned_loose_overrides_are_allowed(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(package, "ROOT", Path(temporary)):
            root = Path(temporary)
            source = root / "output"
            asset = package.Asset("Elder Souls - LOD Output", source, "host-generated")
            payloads = {"meshes/terrain/generated.nif": b"generated mesh",
                        "textures/terrain/generated.dds": b"generated texture"}
            for relative, data in payloads.items():
                file = source / relative
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(data)
            manifest = root / "tools/upgrade/lod_loose_overrides.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({"schema": 1, "files": {
                relative: hashlib.sha256(data).hexdigest() for relative, data in payloads.items()}}))
            package.validate_lod_payload(asset, package.files_for(source))
            unexpected = source / "textures/terrain/unpinned.dds"
            unexpected.write_bytes(payloads["textures/terrain/generated.dds"])
            with self.assertRaises(ValueError):
                package.validate_lod_payload(asset, package.files_for(source))
            unexpected.unlink()
            changed = source / "meshes/terrain/generated.nif"
            changed.write_bytes(b"changed mesh")
            with self.assertRaises(ValueError):
                package.validate_lod_payload(asset, package.files_for(source))
            changed.unlink()
            with self.assertRaises(ValueError):
                package.validate_lod_payload(asset, package.files_for(source))


if __name__ == "__main__":
    unittest.main()
