"""Write an offline curator page from a completed tree placement audit.

Run: python tools/audit/tree_review.py
The page does not approve anything and does not write approvals.json.
Its export is the file build reads when a curator saves it as approvals.json.
"""
from __future__ import annotations

import argparse
import base64
import json
import re
from pathlib import Path

from landscape_seams import ROOT
from tree_clipping import door_triangle, review_cases

LIMIT = 12
GROUPS = (
    ("roads", "Trunk clipping into roads", "disable"),
    ("wayshrines", "Trunk clipping into wayshrines", "disable"),
    ("buildings", "Trunk clipping into buildings", "disable"),
    ("preferred", "Trees on preferred paths", "navcut"),
    ("doors", "Trees on doors and portals", "navcut"),
    ("floating", "Floating trees", "disable"),
    ("buried", "Buried trees", "disable"),
)
EXPLANATIONS = {
    "roads": ("Roads and bridges", "The object intersects a road or bridge."),
    "wayshrines": ("Wayshrines", "The object intersects a wayshrine."),
    "buildings": ("Buildings", "The object intersects a building."),
    "preferred": ("Walking routes", "The object overlaps a route that characters prefer to walk."),
    "doors": ("Doors", "The object overlaps a door approach or a passage between areas."),
    "floating": ("Floating objects", "The object's estimated base is above the ground."),
    "buried": ("Buried objects", "The object's estimated base is below the ground."),
}
REGIONS = {"Tamriel": "Skyrim", "arnimaDUPLICATE003": "Beyond Reach",
           "DLC2SolstheimWorld": "Solstheim", "DLC01FalmerValley": "Forgotten Vale",
           "WyrmstoothWorld": "Wyrmstooth"}


def clip_group(row):
    if row.get("kind") != "trunk clipping":
        return None
    text = f"{row.get('object_edid') or ''} {(row.get('object_model') or '').replace(chr(92), '/')}".casefold()
    if "wayshrine" in text:
        return "wayshrines"
    if "road" in text or "bridge" in text:
        return "roads"
    model = (row.get("object_model") or "").replace("\\", "/").casefold()
    if ("architecture/" in model or "dungeons/" in model) and "water" not in text and "fence" not in text:
        return "buildings"
    return None


def group_rows(findings):
    grouped = {name: [] for name, _, _ in GROUPS}
    for row in findings:
        if row.get("kind") == "floating":
            grouped["floating"].append(row)
        elif row.get("kind") == "buried":
            grouped["buried"].append(row)
        elif row.get("kind") == "navmesh obstruction":
            classes = row.get("navmesh_classes") or []
            if "preferred path" in classes:
                grouped["preferred"].append(row)
            if "door or portal" in classes:
                grouped["doors"].append(row)
        else:
            name = clip_group(row)
            if name:
                grouped[name].append(row)
    return grouped


def measure(row):
    if "delta_units" in row:
        return f"{row['delta_units']:+.1f} units"
    if "crossing_triangle_pairs" in row:
        return f"{row['crossing_triangle_pairs']} triangle pairs"
    if row.get("navmesh_hits") is not None:
        radius = row.get("trunk_radius_units")
        radius_text = f", {radius:.1f}-unit radius" if isinstance(radius, (int, float)) else ""
        return f"{len(row['navmesh_hits'])} triangles{radius_text}"
    return ""


def other_text(row):
    if row.get("object"):
        name = row.get("object_edid") or row.get("object_model") or row["object"]
        provider = row.get("object_provider") or ""
        return f"{name} ({row['object']}, {provider})".strip()
    if row.get("kind") in ("floating", "buried"):
        return row.get("land_height_last_changed_by") or "terrain"
    if row.get("navmesh_classes"):
        return ", ".join(row["navmesh_classes"])
    return ""


def location_text(row):
    cell = row.get("cell")
    cell_text = "" if cell is None else str(cell)
    return " ".join(part for part in (row.get("worldspace_name") or row.get("worldspace") or "", cell_text, row.get("location") or "") if part)


def subject_label(subject):
    if subject.get("name") and subject["name"] != subject.get("edid"):
        return subject["name"]
    stem = subject.get("edid") or Path((subject.get("model") or "").replace("\\", "/")).stem or "Unnamed object"
    stem = re.sub(r"^(?:\d+[A-Z]{2,}_|DLC\d*|DF)[_ -]*", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"([a-z])([A-Z])", r"\1 \2", stem)
    stem = re.sub(r"([A-Z])([A-Z][a-z])", r"\1 \2", stem)
    return re.sub(r"[_\d]+", " ", stem).strip().capitalize() or "Unnamed object"


def display_row(row, approval_list):
    world = row.get("worldspace_name") or row.get("worldspace") or "Unknown region"
    nearest = row.get("nearest_marker") or {}
    return {"id": row.get("id"), "tree": row["tree"], "list": approval_list, "location": location_text(row),
            "region": row.get("hold") or row.get("region") or REGIONS.get(world, world),
            "cell": row.get("cell"), "place": row.get("location") or "Unnamed exterior",
            "nearest": nearest.get("name"), "distance": nearest.get("distance_units"),
            "tree_provider": row.get("tree_provider") or "Not recorded", "other": other_text(row),
            "object_kind": row.get("object_kind") or "Unknown",
            "object_label": subject_label({"name": row.get("object_name"), "edid": row.get("object_edid_name"), "model": row.get("model")}),
            "placement_source": row.get("placement_source") or row.get("tree_provider") or "Not recorded",
            "placement_winner": row.get("placement_winner") or row.get("tree_provider") or "Not recorded",
            "stale_dyndolod": row.get("stale_dyndolod", False),
            "measure": measure(row), "confidence": row.get("confidence") or "unknown",
            "kind": row.get("kind") or ""}


def page_model(report, frames, limit=LIMIT):
    findings = report["findings"]
    by_tree = {}
    for finding in findings:
        by_tree.setdefault(finding["tree"], []).append(finding)
    grouped = group_rows(findings)
    sections = []
    for name, title, approval_list in GROUPS:
        selected = review_cases(grouped[name], limit)
        label, explanation = EXPLANATIONS[name]
        sections.append({"id": name, "title": title, "label": label, "explanation": explanation,
                         "total": len(grouped[name]), "list": approval_list,
                         "rows": [{**display_row(row, approval_list),
                                   "findings": [display_row(finding, approval_list) for finding in by_tree[row["tree"]]]}
                                  for row in selected]})
    blocked = {row["tree"] for row in findings if door_triangle(row)}
    allowed = {
        "disable": sorted({row["tree"] for row in findings if not row.get("disable_blocked_reason")}),
        "navcut": sorted({row["tree"] for row in findings if row.get("dark_forests") and row["tree"] not in blocked}),
    }
    for section in sections:
        for row in section["rows"]:
            row["door_triangle"] = row["tree"] in blocked
            row["disable_blocked_reason"] = next((finding.get("disable_blocked_reason") for finding in by_tree[row["tree"]]
                                                  if finding.get("disable_blocked_reason")), "")
    return {"schema": report.get("schema"), "counts": report.get("counts", {}), "inputs": report["inputs"],
            "sections": sections, "frames": frames, "limit": limit, "allowed": allowed,
            "known": sorted(by_tree)}


def load_frames(folder):
    frames = []
    if not folder.is_dir():
        return frames
    manifest_path = folder / "manifest.json"
    rows, unavailable = [], []
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        rows = manifest.get("rows", [])
        unavailable = manifest.get("unavailable_cases", [])
    by_id = {row.get("id"): row for row in rows}
    for path in sorted(folder.glob("*.png")):
        row = by_id.get(path.stem, {})
        if row.get("case") in unavailable or any(path.stem.startswith(f"review-{case}-") for case in unavailable):
            continue
        frames.append({"id": path.stem, "case": row.get("case"),
                       "caption": row.get("caption") or path.stem,
                       "src": f"{folder.name}/{path.name}", "target": row.get("target"),
                       "angle": row.get("angle") or "Context"})
    return frames


def render_page(model):
    payload = json.dumps(model, ensure_ascii=False).replace("<", "\\u003c")
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    viewer = Path(__file__).with_name("tree_review_scene.js").read_text(encoding="utf-8")
    return template.replace("/* REVIEW_DATA */", payload).replace("/* SCENE_VIEWER */", viewer)


def attach_cases(frames, screenshots):
    by_id = {row["id"]: row.get("case") for row in screenshots.get("rows", [])}
    for frame in frames:
        frame["case"] = frame.get("case") or by_id.get(frame["id"])
        if not frame.get("caption") or frame["caption"] == frame["id"]:
            frame["caption"] = frame["id"]
    return frames


def write_review_page(out, limit=LIMIT):
    out = Path(out)
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    screenshots = json.loads((out / "screenshot-rows.json").read_text(encoding="utf-8")) if (out / "screenshot-rows.json").is_file() else {"rows": []}
    frame_folder = out / "frames-review" if (out / "frames-review" / "manifest.json").is_file() else out / "frames"
    frames = attach_cases(load_frames(frame_folder), screenshots)
    model = page_model(report, frames, limit)
    for name in ("disable", "navcut"):
        source = out / f"{name}-list.json"
        if source.is_file():
            listed = {row["tree"] for row in json.loads(source.read_text(encoding="utf-8"))["references"]}
            model["allowed"][name] = sorted(listed & set(model["allowed"][name]))
    from tree_scene import build_scenes, three_module, orbit_module
    selected = {row["id"]: row for section in model["sections"] for row in section["rows"]}
    by_tree = {}
    for finding in report["findings"]:
        by_tree.setdefault(finding["tree"], []).append(finding)
    cases = [{**row, "list": selected[row["id"]]["list"],
              "contact_points": [finding["contact_point"] for finding in by_tree[row["tree"]]
                                 if finding.get("contact_point") and finding["id"] != row["id"]]}
             for row in report["findings"] if row["id"] in selected]
    scenes = build_scenes(out, cases)
    model["scenes"] = {}
    for case, path in scenes.items():
        target = path.with_suffix(".js")
        data = path.read_text(encoding="utf-8").replace("<", "\\u003c")
        subject = json.loads(data).get("subject", {})
        selected[case].update(object_kind=subject.get("type") or selected[case]["object_kind"],
                              object_label=selected[case]["object_label"],
                              placement_source=subject.get("placement_source") or selected[case]["placement_source"],
                              placement_winner=subject.get("placement_winner") or selected[case]["placement_winner"])
        target.write_text(f"window.treeSceneLoaded({json.dumps(case)}, {data});", encoding="utf-8")
        model["scenes"][case] = target.relative_to(out).as_posix()
    model["orbit"] = base64.b64encode(orbit_module().read_bytes()).decode("ascii")
    model["three"] = base64.b64encode(three_module().read_bytes()).decode("ascii")
    page = render_page(model)
    target = out / "review.html"
    target.write_text(page, encoding="utf-8")
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/clipping")
    parser.add_argument("--limit", type=int, default=LIMIT)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be at least 1")
    path = write_review_page(args.out, args.limit)
    print(path)


if __name__ == "__main__":
    main()
