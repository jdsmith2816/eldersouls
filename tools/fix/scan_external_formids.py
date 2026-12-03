"""Find collision FormID literals in loose files and BSA script/config members."""
from __future__ import annotations

import argparse
import json
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import ROOT
from wjlib import BsaReader

TEXT = {".ini", ".json", ".cfg", ".txt", ".toml", ".yaml", ".yml", ".xml", ".psc"}
SCRIPT = {".pex"}
LITERAL = re.compile(rb"(?i)(?<![0-9a-f])(?:0x)?(?:0?10030a7|0*30a7|12455|16789671)(?![0-9a-f])")


def inspect(data, name):
    suffix = Path(name).suffix.casefold()
    if suffix in TEXT:
        matches = list(LITERAL.finditer(data))
        if not matches:
            return None
        return {"path": name, "kind": "text", "matches": [data[max(0,m.start()-100):m.end()+100].decode("utf-8", "replace") for m in matches]}
    if suffix in SCRIPT:
        offsets = []
        for value in (0x30A7, 0x010030A7):
            for endian in ("<", ">"):
                needle = struct.pack(endian + "I", value)
                start = 0
                while (index := data.find(needle, start)) >= 0:
                    offsets.append({"offset": index, "integer": value, "endian": endian})
                    start = index + 1
        if offsets:
            return {"path": name, "kind": "pex", "matches": offsets,
                    "getFormFromFile": b"getformfromfile" in data.lower(), "getForm": b"getform" in data.lower(),
                    "updateMasterString": b"update.esm" in data.lower()}
    if suffix == ".seq" and any(struct.pack("<I", value) in data for value in (0x30A7, 0x010030A7)):
        return {"path": name, "kind": "seq"}
    return None


def scan(lane):
    hits = []
    counts = {"looseText": 0, "loosePex": 0, "bsaText": 0, "bsaPex": 0,
              "looseSeq": 0, "bsaSeq": 0, "bsa": 0, "keyedAssets": 0}
    roots = [lane / "mods", lane / "overwrite", lane / "profiles", lane / "Stock Game" / "Data"]
    keyed = []
    for root in roots:
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            suffix = path.suffix.casefold()
            name = str(path.relative_to(lane))
            if suffix in TEXT or suffix in SCRIPT:
                counts["loosePex" if suffix in SCRIPT else "looseText"] += 1
                hit = inspect(path.read_bytes(), name)
                if hit:
                    hits.append(hit)
            if suffix in {".nif", ".dds", ".seq"} and "0030a7" in path.name.casefold():
                keyed.append(name)
            if suffix == ".seq":
                counts["looseSeq"] += 1
                hit = inspect(path.read_bytes(), name)
                if hit:
                    hits.append(hit)
            if suffix != ".bsa":
                continue
            counts["bsa"] += 1
            with_archive = BsaReader(path)
            try:
                for member in with_archive.files:
                    ext = Path(member).suffix.casefold()
                    if ext in {".nif", ".dds", ".seq"} and "0030a7" in Path(member).name.casefold():
                        keyed.append(name + ":" + member)
                    if ext == ".seq":
                        counts["bsaSeq"] += 1
                        hit = inspect(with_archive.read(member), name + ":" + member)
                        if hit:
                            hits.append(hit)
                    if ext not in TEXT and ext not in SCRIPT:
                        continue
                    counts["bsaPex" if ext in SCRIPT else "bsaText"] += 1
                    hit = inspect(with_archive.read(member), name + ":" + member)
                    if hit:
                        hits.append(hit)
            finally:
                with_archive.close()
    counts["keyedAssets"] = len(keyed)
    return {"counts": counts, "hits": hits, "keyedAssets": keyed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lane", type=Path, default=ROOT / "lanes" / "classic")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = scan(args.lane)
    args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result["counts"]))
    print(f"Found {len(result['hits'])} candidate files")


if __name__ == "__main__":
    main()
