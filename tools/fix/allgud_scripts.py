"""Build AllGUD's xEdit 4.1 scripts from the hash-pinned 1.5.3 inputs.

Only ARMA container names and leading meshes\\ prefixes change. Upstream scripts
remain outside the repository. Outputs and a receipt go to scratch.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import MO2, ROOT

PINS = {
    "AllGUD AlternateTextureModelsplosion.pas": "6184af016ce71c757adac0df67a8a80abfd8d773ed0a8139f4e5947b86f90175",
    "AllGUD Weapon Mesh Generator.pas": "b8fd425d62d31d3935b5bbe5bbad0348be7bd306e6431ff24101595a0f41a426",
}


def patch_script(name: str, source: bytes) -> bytes:
    if hashlib.sha256(source).hexdigest() != PINS[name]:
        raise ValueError(f"Changed AllGUD input: {name}")
    text = source.decode("utf-8-sig")
    newline = "\r\n" if "\r\n" in text else "\n"
    text = text.replace("\r\n", "\n")
    if name == "AllGUD AlternateTextureModelsplosion.pas":
        old = "GenerateAlternateMesh(ArmorAddon, 'Male world model\\MOD2', 'Male world model\\MO2S', false);"
        new = old.replace("Male world model", "Male Biped Model")
        if text.count(old) != 1 or text.count("  model := GetEditValue(modl);") != 1:
            raise ValueError("Alternate texture patch sites changed")
        text = text.replace(old, new).replace(
            "  model := GetEditValue(modl);",
            "  model := GetEditValue(modl);\n"
            "  if Pos('meshes\\', LowerCase(model)) = 1 then\n"
            "    Delete(model, 1, 7);",
        )
        for suffix in ("MO3T", "MO3S", "MOD3"):
            old = f"newElement, 'Female world model\\{suffix}'"
            if text.count(old) != 1:
                raise ValueError(f"Female container patch site changed: {suffix}")
            text = text.replace(old, old.replace("Female world model", "Female Biped Model"))
    else:
        for suffix in ("MOD2", "MO2S"):
            old = f"recAA, 'Male world model\\{suffix}'"
            if text.count(old) != 1:
                raise ValueError(f"Shield container patch site changed: {suffix}")
            text = text.replace(old, old.replace("Male world model", "Male Biped Model"))
        for variable, count in (("s", 2), ("sAA", 1)):
            old = f"{variable} := StringReplace(lowercase({variable}), 'meshes\\', '', rfIgnoreCase);"
            if text.count(old) != count:
                raise ValueError(f"Mesh prefix patch sites changed: {variable}")
            text = text.replace(old, f"Delete({variable}, 1, 7);")
    return ("\ufeff" if source.startswith(b"\xef\xbb\xbf") else "").encode("utf-8") + text.replace("\n", newline).encode("utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=MO2 / "tools/xEdit/Edit Scripts")
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/allgud/scripts")
    args = parser.parse_args()
    outputs = {name: patch_script(name, (args.source / name).read_bytes()) for name in PINS}
    args.out.mkdir(parents=True, exist_ok=True)
    receipt = []
    for name, payload in outputs.items():
        (args.out / name).write_bytes(payload)
        receipt.append({"name": name, "input_sha256": PINS[name],
                        "output_sha256": hashlib.sha256(payload).hexdigest(), "bytes": len(payload)})
    (args.out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
