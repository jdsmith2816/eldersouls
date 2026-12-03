"""Verify a CK race/sex export and record its NIF/DDS pairs by origin plugin and FormID."""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import MO2, ROOT

TARGETS = {"adult": "SynthNPCsWithFaces", "children": "FaceGenChildren", "astrid": "FaceGenAstridEnd"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pass_name", choices=TARGETS)
    parser.add_argument("--race")
    parser.add_argument("--races", nargs="+", help="Verify a merged single-sex race batch")
    parser.add_argument("--label", help="Short report label for a merged batch")
    parser.add_argument("--sex", choices=["female", "male"])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--edid", action="append", help="Verify only these exact audited EditorIDs")
    args = parser.parse_args()
    if args.races and (args.race or args.sex is None or not args.label):
        parser.error("--races requires --sex and --label and cannot be combined with --race")
    races = args.races or ([args.race] if args.race else [])
    state = ROOT / ".scratch" / "facegen"
    targets = json.loads((state / (TARGETS[args.pass_name] + "-targets.json")).read_text())
    targets = [n for n in targets if (not races or n["race"] in races)
               and (args.sex is None or n["sex"] == args.sex)]
    if args.edid:
        wanted = set(args.edid)
        targets = [n for n in targets if n["edid"] in wanted]
        if {n["edid"] for n in targets} != wanted:
            raise SystemExit("A requested diagnostic EditorID is not in the audited race/sex batch.")
    if not targets:
        raise SystemExit("The requested race/sex batch has no targets.")
    root = args.output or MO2 / "overwrite"
    path = state / "generated-manifest.json"
    manifest = json.loads(path.read_text()) if path.exists() else {}
    failures, rows = [], {}
    for target in targets:
        key = target["plugin"].casefold() + "|" + target["formId"]
        nif, dds = root / target["nif"], root / target["dds"]
        if not nif.is_file() or not dds.is_file():
            failures.append({"key": key, "failure": "missing pair", "nif": nif.is_file(), "dds": dds.is_file()})
            continue
        raw = dds.read_bytes()
        if len(raw) < 128 or raw[:4] != b"DDS " or struct.unpack_from("<II", raw, 12) != (2048, 2048):
            failures.append({"key": key, "failure": "DDS is not 2048 by 2048"})
            continue
        geometry = nif.read_bytes()
        tint = ("facegendata/facetint/" + target["plugin"] + "/" + target["formId"] + ".dds").casefold().encode()
        if tint not in geometry.replace(b"\\", b"/").lower():
            failures.append({"key": key, "failure": "NIF does not reference its expected tint"})
            continue
        rows[key] = {**target, "nifBytes": len(geometry), "ddsBytes": len(raw),
                     "nifSha256": hashlib.sha256(geometry).hexdigest(),
                     "ddsSha256": hashlib.sha256(raw).hexdigest(), "provider": str(root.relative_to(ROOT))}
    label = args.pass_name + ("-" + args.race if args.race else "") + ("-" + args.sex if args.sex else "")
    if args.label:
        label = args.pass_name + "-" + args.label
    if args.edid:
        label += "-" + "-".join(sorted(set(args.edid)))
    (state / ("check-" + label + ".json")).write_text(json.dumps({"expected": len(targets), "verified": len(rows), "failures": failures}, indent=2) + "\n")
    if failures:
        raise SystemExit(f"{label}: {len(failures)} failed pairs; see check-{label}.json")
    manifest.update(rows)
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(manifest, indent=2) + "\n")
    pending.replace(path)
    print(f"Verified {len(rows)} 2048-tint NIF/DDS pairs for {label}; recorded {len(manifest)} total pairs.")


if __name__ == "__main__":
    main()
