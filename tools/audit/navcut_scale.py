"""Build and measure disposable NAVCUT scale arms. Never changes the release profile."""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/dev"))
import tree_clipping as clipping
from tree_navcut import stage_model
from tree_geometry import Geometry
import lane

OUT = ROOT / ".scratch/navcut-scale"
AUDIT = ROOT / ".scratch/clipping"
ARMS = {"A": "none", "B": "boxes", "C": "prisms"}


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def prepare(args):
    if not args.test_only_all_candidates:
        raise ValueError("Explicit --test-only-all-candidates is required; approvals are not changed")
    paths = clipping.release(args.instance, "1. Elder Souls")
    stamp = clipping.fingerprint(paths, args.instance, "1. Elder Souls")
    selected = read(AUDIT / "navcut-list.json")
    if selected["inputs"] != stamp:
        old = selected["inputs"]
        if old["plugins"] != stamp["plugins"] or any(old["profile"][k] != stamp["profile"][k] for k in ("plugins.txt", "loadorder.txt")):
            raise ValueError("Current audit plugin inputs differ; rerun the audit")
        dump(OUT / "modlist-drift.json", {"audit": old["profile"], "current": stamp["profile"],
             "policy": "Test-only modlist drift; every audited mesh is hash/provider checked before build."})
    with gzip.open(AUDIT / "record-snapshot.json.gz", "rt", encoding="utf-8") as stream:
        state = json.load(stream)
    rows = selected["references"]
    bases = {state["refs"][r["tree"]]["base"] for r in rows}
    models = {state["bases"][b]["model"] for b in bases}
    assets = clipping.Assets(args.instance, "1. Elder Souls", paths)
    geometry = Geometry(assets, AUDIT)
    profiles = {}
    for row in rows:
        model = state["bases"][state["refs"][row["tree"]]["base"]]["model"]
        profiles.setdefault(model, row["trunk"])
    for model in models:
        provider, data = assets.asset("meshes\\" + model)
        expected = selected["asset_inputs"]["meshes\\" + model.replace("/", "\\").lower()]
        if data is None or hashlib.sha256(data).hexdigest() != expected["sha256"] or provider != expected["provider"]:
            raise ValueError(f"Changed audited model {model}")
    box_out = OUT / "B"
    box_out.mkdir(parents=True, exist_ok=True)
    clipping.build_plan(args, state, stamp, paths, [], rows, box_out)
    model_out = OUT / "C"
    staged, errors = [], []
    for index, model in enumerate(sorted(models)):
        expected = selected["asset_inputs"]["meshes\\" + model.replace("/", "\\").lower()]
        try:
            result = stage_model(geometry, model, model_out / "meshes" / model, expected["sha256"], profiles[model])
            staged.append(result)
        except Exception as error:
            errors.append({"model": model, "error": repr(error)})
        dump(OUT / "model-build.json", {"staged": staged, "errors": errors})
        print(f"model {index+1}/{len(models)} errors={len(errors)}", flush=True)
    if errors and not args.allow_rejected_models:
        raise RuntimeError(f"{len(errors)} model builds failed; use --allow-rejected-models only for an explicitly scoped comparison")
    for error in errors:
        model = error["model"]
        target = model_out / "meshes" / model
        provider, data = assets.asset("meshes\\"+model)
        source = OUT / "diagnostic-input.nif"
        source.write_bytes(data)
        changed = []
        with geometry.reader(str(source)) as original, geometry.reader(str(target)) as rewritten:
            for before, after in zip(original.shapes, rewritten.shapes):
                fields = {}
                for field in ("verts", "tris", "normals", "colors"):
                    left, right = np.asarray(getattr(before, field)), np.asarray(getattr(after, field))
                    if not np.array_equal(left, right):
                        fields[field] = {"before_shape": list(left.shape), "after_shape": list(right.shape),
                                         "max_absolute_delta": float(np.max(np.abs(left-right))) if left.shape == right.shape and left.size else None}
                if bytes(before.transform) != bytes(after.transform):
                    fields["transform"] = "changed"
                if dict(before.textures) != dict(after.textures):
                    fields["textures"] = "changed"
                if fields:
                    changed.append({"shape": before.name, "fields": fields})
        error["changed_fields"] = changed
        target.unlink()
        source.unlink()
    dump(OUT / "model-build.json", {"staged": staged, "errors": errors})
    passed_models = {r["model"] for r in staged}
    passed_bases = {b for b in bases if state["bases"][b]["model"] in passed_models}
    plan = {"paths": [str(p.resolve()) for p in paths], "output": str(model_out.resolve()),
            "disables": [], "navcuts": [], "references": {}, "navcutTemplate": None,
            "modelBases": sorted(b for b in passed_bases if state["bases"][b]["kind"] == "TREE"),
            "testOnlyStaticBases": sorted(b for b in passed_bases if state["bases"][b]["kind"] == "STAT")}
    dump(OUT / "model-plan.json", plan)
    subprocess.run(["dotnet", "run", "--project", str(ROOT / "tools/audit/TreePlacementPatch"), "--", str(OUT / "model-plan.json")], check=True)
    affected = [r for r in state["refs"].values() if not clipping.excluded_reference(r) and not r["flags"] & 0x20
                and state["bases"].get(r["base"], {}).get("model") in passed_models]
    coverage = {"B_candidates": len(rows), "C_bases": len(passed_bases), "C_models": len(passed_models),
                "C_base_types": dict(Counter(state["bases"][b]["kind"] for b in passed_bases)),
                "C_excluded_models": errors,
                "C_excluded_candidate_refs": sum(state["refs"][r["tree"]]["base"] not in passed_bases for r in rows),
                "C_all_placed_refs": len(affected), "C_exterior_refs": sum(bool(r["world"]) for r in affected),
                "C_flagged_base_refs": sum(r["base"] in passed_bases for r in affected), "inputs": stamp}
    dump(OUT / "coverage.json", coverage)
    route = []
    # Fixed hold targets select actual audited navmesh rather than a guessed ground height.
    for name, grid, world in [("Haafingar", (-21, 22), "00003c:skyrim.esm"),
                              ("Falkreath", (-16, -11), "00003c:skyrim.esm"),
                              ("Reach", (-29, 0), "00003c:skyrim.esm"),
                              ("Rift", (29, -10), "00003c:skyrim.esm"),
                              ("Whiterun hold", (7, 10), "00003c:skyrim.esm"),
                              ("Solstheim dense", (17, 12), "000800:dragonborn.esm")]:
        candidates = [m for m in state["nav"].values() if (m.get("world") or "").lower() == world and m.get("grid")]
        mesh = min(candidates, key=lambda m: (abs(m["grid"][0]-grid[0])+abs(m["grid"][1]-grid[1]), -len(m["triangles"])))
        vertices = np.asarray(mesh["vertices"])
        valid = [t for t in mesh["triangles"] if not t[6] & (8 | 0x200)]
        if not valid:
            raise ValueError(f"No valid triangles for {name}")
        centers = vertices[np.asarray(valid)[:, :3]].mean(axis=1)
        start = centers[len(centers)//2]
        finish = min(centers, key=lambda p: abs(float(np.linalg.norm(p[:2]-start[:2]))-600))
        route.append({"name": name, "world": world, "grid": mesh["grid"], "navmesh": mesh["key"],
                      "start": (start+[0, 0, 16]).tolist(), "finish": (finish+[0, 0, 16]).tolist(),
                      "candidate_boxes_cell": sum((state["refs"][r["tree"]]["world"] or "").lower() == world and
                          [int(v//4096) for v in state["refs"][r["tree"]]["position"][:2]] == mesh["grid"] for r in rows)})
    dump(OUT / "route.json", route)
    print(json.dumps(coverage, indent=2), flush=True)


def install(args):
    lane.require_closed(args.instance)
    if not (OUT / "coverage.json").exists():
        raise ValueError("Complete prepare first")
    source = args.instance / "profiles/Dev - Classic"
    for arm, description in ARMS.items():
        profile = args.instance / "profiles" / f"Dev - Navcut {arm}"
        profile.mkdir(exist_ok=True)
        for item in source.iterdir():
            if item.is_file() and (item.suffix.lower() in {".ini", ".txt"}):
                shutil.copy2(item, profile / item.name)
        excluded_mods = {"Debug Menu Harness (dev only)", "Debug Menu (dev only)", "MCM Helper (dev only)", "Elder Souls VM Watch (dev)"}
        modlist = profile / "modlist.txt"
        modlist.write_text("\n".join("-"+line[1:] if line[1:] in excluded_mods else line
                                    for line in modlist.read_text(encoding="utf-8-sig").splitlines())+"\n", encoding="utf-8")
        for filename in ("plugins.txt", "loadorder.txt"):
            path = profile / filename
            path.write_text("\n".join(line for line in path.read_text(encoding="utf-8-sig").splitlines()
                                     if line.lstrip("*").casefold() not in {"debugmenu.esp", "mcmhelper.esp"})+"\n", encoding="utf-8")
        (profile / "saves").mkdir(exist_ok=True)
        seed = source / "saves/ClassicSmoke.ess"
        for ext in (".ess", ".skse"):
            p = seed.with_suffix(ext)
            if p.exists():
                shutil.copy2(p, profile / "saves" / p.name)
        if arm == "A":
            continue
        mod_name = f"Navcut Scale {arm} (dev only)"
        mod = args.instance / "mods" / mod_name
        shutil.copytree(OUT / arm / ("staged" if arm == "B" else ""), mod, dirs_exist_ok=True)
        plugin = f"Elder Souls - {'Tree' if arm == 'B' else 'Model'} Navcuts.esp"
        modlist = profile / "modlist.txt"
        modlist.write_text("+"+mod_name+"\n"+modlist.read_text(encoding="utf-8-sig"), encoding="utf-8")
        for filename, prefix in (("plugins.txt", "*"), ("loadorder.txt", "")):
            p = profile / filename
            p.write_text(p.read_text(encoding="utf-8-sig").rstrip()+"\n"+prefix+plugin+"\n", encoding="utf-8")
        (mod / "meta.ini").write_text("[General]\nnotes=Test only, no curator approvals, never ship.\n", encoding="utf-8")
    dump(OUT / "installed.json", {"profiles": [f"Dev - Navcut {a}" for a in ARMS], "release_changed": False})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare", "install"])
    parser.add_argument("--instance", type=Path, default=ROOT / "MO2")
    parser.add_argument("--test-only-all-candidates", action="store_true")
    parser.add_argument("--allow-rejected-models", action="store_true", help="Test-only partial model arm; records every excluded model/reference")
    args = parser.parse_args()
    {"prepare": prepare, "install": install}[args.command](args)


if __name__ == "__main__":
    main()
