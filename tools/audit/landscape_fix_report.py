"""Compare the staged LAND overlay, retain all 54 triage rows, and prepare camera views."""
from __future__ import annotations

import argparse
import base64
from collections import Counter
import gzip
import json
from pathlib import Path
import struct

import landscape_seams as seams

ROOT = seams.ROOT
NORMAL_TRIAGE_DEGREES = 15


def land_rows(path, keys):
    lands, metadata = {}, {}
    with gzip.open(path, "rt", encoding="utf-8-sig") as stream:
        for line in stream:
            row = json.loads(line)
            if row["kind"] == "cell" and row["key"] in keys:
                metadata[row["key"]] = row
                if row.get("land"):
                    lands[row["key"]] = row
    return lands, metadata


def point(row):
    qa = int(row["edge"].split("q")[1].split("-")[0]) if "q" in row["edge"] else 0
    if row["kind"] == "texture":
        direction = ("E" if row["edge"] in ("internal:q0-q1", "internal:q2-q3") else "N") if "internal" in row["edge"] else row["edge"][0]
        x, y = seams.QDIR[direction][row.get("worst_sample", 8)]
        x, y = x + (qa % 2) * 16, y + (qa // 2) * 16
    else:
        x, y = seams.DIRECTIONS[row["edge"]][row.get("worst_sample", 16)]
    return x, y


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, default=ROOT / ".scratch/landscape-audit")
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/landscape-fix")
    args = parser.parse_args()
    args.out = args.out.resolve()
    if not args.out.is_relative_to((ROOT / ".scratch").resolve()):
        parser.error("Reports must remain under .scratch")
    before = json.loads((args.before / "report.json").read_text(encoding="utf-8"))
    after = json.loads((args.out / "audit/report.json").read_text(encoding="utf-8"))
    old = {row["id"]: row for row in before["findings"]}
    new = {row["id"]: row for row in after["findings"]}
    introduced = sorted(new.keys() - old.keys())
    removed = sorted(old.keys() - new.keys())
    height_id = "000800:Dragonborn.esm|7,10|E|height"
    normal_id = "000800:Dragonborn.esm|7,10|E|normal"
    corners = {"00EEB5:Dragonborn.esm": (32, 32), "00EEB4:Dragonborn.esm": (0, 32)}
    assert not introduced, f"The overlay introduced findings: {introduced}"
    assert height_id in removed and normal_id in removed, "The intended height and normal findings must disappear"
    assert len([row for row in old.values() if row["relative_to_1_5_3"] == "new"]) == 54
    # Closed-city LAND can be under meshes. Rank the strongest remaining settlement candidates,
    # but do not turn proximity into a claim that the seam is exposed.
    settlements = [row for row in before["findings"] if row["relative_to_1_5_3"] == "inherited"
                   and row["kind"] in ("height", "texture")
                   and (row.get("nearest_settlement") or {}).get("distance_units", 1000000) <= 2048]
    settlements.sort(key=lambda row: (row["kind"] != "height",
                    -row.get("max_height_difference", row.get("max_weight_difference", 0)),
                    row["nearest_settlement"]["distance_units"], row["id"]))
    settlements = settlements[:5]
    selected = [old[height_id], *settlements]
    keys = {side["terrain_cell_key"] for row in before["findings"] if row["relative_to_1_5_3"] == "new"
            for side in (row["a"], row["b"])} | {row["a"]["terrain_cell_key"] for row in selected}
    keys.update(corners)
    lands, metadata = land_rows(args.before / "classic.jsonl.gz", keys)
    patched, patched_metadata = land_rows(args.out / "audit/classic.jsonl.gz", {"00EE94:Dragonborn.esm", *corners})
    original = lands["00EE94:Dragonborn.esm"]["land"]
    replacement = patched["00EE94:Dragonborn.esm"]["land"]
    heights = lambda land: seams.decode_vhgt(land["offset"], base64.b64decode(land["gradients"]))
    a, b = heights(original), heights(replacement)
    changed = [{"x": i % 33, "y": i // 33, "before": value, "after": b[i]}
               for i, value in enumerate(a) if value != b[i]]
    assert [(r["x"], r["y"]) for r in changed] == [(32, y) for y in range(9, 13)]
    assert original["layers"] == replacement["layers"], "Texture layers must remain unchanged"
    assert original["key"] == replacement["key"]
    for component in ("normals", "colors"):
        x, y = (base64.b64decode(land[component]) for land in (original, replacement))
        assert all(x[i*3:i*3+3] == y[i*3:i*3+3] for i in range(1089) if i % 33 != 32), component
    ignore = {"land", "plugin"}
    assert {k: v for k, v in metadata["00EE94:Dragonborn.esm"].items() if k not in ignore} == {
        k: v for k, v in patched_metadata["00EE94:Dragonborn.esm"].items() if k not in ignore}
    for key, (cx, cy) in corners.items():
        previous, current = lands[key]["land"], patched[key]["land"]
        assert heights(previous) == heights(current), f"Corner closure moved terrain in {key}"
        assert previous["layers"] == current["layers"]
        assert previous["key"] == current["key"]
        for component in ("normals", "colors"):
            x, y = (base64.b64decode(land[component]) for land in (previous, current))
            assert all(x[i*3:i*3+3] == y[i*3:i*3+3] for i in range(1089) if i != cy*33+cx), key
        assert {k: v for k, v in metadata[key].items() if k not in ignore} == {
            k: v for k, v in patched_metadata[key].items() if k not in ignore}
    classifications = []
    for row in before["findings"]:
        if row["relative_to_1_5_3"] != "new":
            continue
        if row["id"] == height_id:
            classification, confidence = "real tear", "record-proven gap; exposure inferred"
            evidence = "Four shared samples differ by 24, 8, 16 and 96 units. Each baseline agrees internally. The stale side is Dark Forests; the authority is current Dragonborn."
        elif row["id"] == normal_id:
            classification, confidence = "real tear companion", "corrected boundary normals; exposure inferred"
            evidence = f"The same broken edge differs by {row['max_angle_degrees']:.3f} degrees. Match current Dragonborn's boundary normals with the height repair."
        elif row["kind"] == "color":
            classification, confidence = "noise", "record-proven equivalent neutral colors"
            for side, direction in (("a", row["edge"]), ("b", {"E": "W", "N": "S"}[row["edge"]])):
                colors = lands[row[side]["terrain_cell_key"]]["land"]["colors"]
                if colors:
                    data = base64.b64decode(colors)
                    assert all(data[(y*33+x)*3:(y*33+x)*3+3] == bytes([255]*3) for x, y in seams.DIRECTIONS[direction])
            evidence = "One side omits VCLR; the other stores neutral white at every shared sample. Missing vertex color uses neutral white. This is a representation warning, not a color discontinuity."
        elif row["kind"] == "texture":
            classification, confidence = "noise candidate", "offline triage, not proof of invisibility"
            evidence = f"The maximum weight delta is {row['max_weight_difference']:.6f}, at one flagged vertex, not a full-weight break. Both winners and the boundary author are Dragonborn. It matches the Classic official baseline. Snow and rock pixel contrast and walkability were not inspected."
        else:
            classification, confidence = "noise candidate", "offline lighting threshold, not proof of invisibility"
            assert row["max_angle_degrees"] < NORMAL_TRIAGE_DEGREES
            evidence = f"A normal-only mismatch of {row['max_angle_degrees']:.3f} degrees, below the {NORMAL_TRIAGE_DEGREES}-degree offline triage cutoff. There is no new height gap or full-weight texture seam on this boundary. Baseline: {row['vanilla']}."
        classifications.append({"id": row["id"], "classification": classification, "confidence": confidence,
                                "evidence": evidence, "command": row["command"], "fixed": row["id"] in removed})
    worsened = []
    for key in old.keys() & new.keys():
        for metric in ("max_height_difference", "max_weight_difference", "max_angle_degrees", "max_channel_difference"):
            if metric in old[key] and metric in new[key] and new[key][metric] > old[key][metric] + 1e-6:
                worsened.append({"id": key, "metric": metric, "before": old[key][metric], "after": new[key][metric]})
    assert not worsened, f"Existing findings worsened: {worsened}"
    views = []
    for i, row in enumerate(selected):
        x, y = point(row)
        ground = heights(lands[row["a"]["terrain_cell_key"]]["land"])[y * 33 + x]
        if i == 0:
            ground = row["heights_b"][row["worst_sample"]]
        views.append({"name": "bonemist-fixed" if i == 0 else f"inherited-settlement-{i}",
                      "finding": row["id"], "cow": row["command"], "world": row["world"],
                      "position": [row["a"]["cell"][0]*4096+x*128, row["a"]["cell"][1]*4096+y*128, ground],
                      "height_above_ground": 192, "pitch_degrees": 18, "yaw_degrees": 0,
                      "note": "Exposure and mesh occlusion require the later screenshot session."})
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "screenshots.json").write_text(json.dumps({"schema": 1, "views": views}, indent=2), encoding="utf-8")
    plugin = args.out / "mod/Elder Souls - Landscape Fixes.esp"
    verification = {"introduced": introduced, "removed": removed, "worsened": worsened,
                    "height_changes": changed, "off_target_edge_vertices_unchanged": 1056,
                    "interior_vertices_unchanged": 961,
                    "layers_unchanged": True, "cell_metadata_unchanged": True,
                    "corner_closure": {key: list(point) for key, point in corners.items()},
                    "corner_land_heights_unchanged": True,
                    "plugin_sha256": seams.digest(plugin), "esl": bool(struct.unpack_from("<I", plugin.read_bytes(), 8)[0] & 0x200),
                    "before_counts": before["counts"], "after_counts": after["counts"]}
    (args.out / "verification.json").write_text(json.dumps(verification, indent=2), encoding="utf-8")
    (args.out / "classification.json").write_text(json.dumps(classifications, indent=2), encoding="utf-8")
    lines = ["# Classic terrain seam repair", "", "Fix the terrain seams that Classic adds relative to 1.5.3 without changing mod-owned interior terrain.", "",
             "## Result", "", "The staged ESL-flagged plugin repairs the 96-unit Bonemist Crypt gap and its 17.282-degree normal discontinuity. The overlay audit removes both findings. It introduces no findings and increases no existing maximum mismatch.", "",
             "The audit starts with 54 new findings. One is a height gap. Its normal discontinuity is a companion finding. Eight color warnings compare omitted VCLR with neutral white. The remaining 43 normal-only findings and one partial texture mismatch are noise candidates under the offline triage policy below, not visually cleared locations.", "",
             "## Classification limits", "", "The 15-degree normal cutoff is an explicit triage policy, not a measured human visibility threshold. Normal differences below it can still be visible under directional lighting. The partial texture cutoff distinguishes the requested full-weight seams, not every possible visible material transition. No renderer, mesh occlusion, road graph, asset pixel contrast or screenshot was inspected. Do not read the noise-candidate label as proof of invisibility. All 54 rows retain their evidence below.", "",
             "## Root cause and chosen side", "", old[height_id]["regression_explanation"], "",
             "The patch targets LAND 011175 in Dragonborn.esm, under CELL 00EE94 at Solstheim 7,10. It uses the west edge of LAND 011176 at 8,10. Only east-edge height samples 9 through 12 change. The other 1,085 height samples, including every interior sample, remain unchanged. Boundary normals and colors match the authority. Exported texture layers remain identical. Two additional LAND overrides, 011154 and 011155 in Dragonborn.esm, close the same shared normal at the southwest corner of the repaired edge. Their heights do not move. The first audit caught a new 0.453-degree corner mismatch without that closure. The final patch has three LAND overrides in one plugin. It carries the winning CELL and WRLD metadata wrappers but no placed-reference or navmesh child records.", "",
             "A new list-owned plugin is cleaner than General Patch because the terrain repair has independent hash pins, a reproducible builder and no dependency on the Group B regeneration pass. The manifest loads it after Synthesis.esp, beyond Dark Forests and the generated metadata forwards. It remains staged. Applying the manifest was not run.", "",
             "## Changed height samples", "", "| Vertex | Before | After |", "| --- | --- | --- |"]
    lines += [f"| {r['x']},{r['y']} | {r['before']:g} | {r['after']:g} |" for r in changed]
    lines += ["", "## All 54 new findings", "", "| Finding | Classification | Evidence | Teleport |", "| --- | --- | --- | --- |"]
    lines += [f"| `{r['id'].replace('|', ' / ')}` | {r['classification']} | {r['evidence']} | `{r['command']}` |" for r in classifications]
    lines += ["", "## Top five inherited settlement candidates", "", "These remain unchanged. The ranking selects height or texture findings within 2,048 units of a settlement marker, then sorts geometry first, severity descending and marker distance ascending. Proximity is not proof that a player can see the LAND. In particular, closed-city meshes can cover Markarth, Windhelm and Solitude terrain. The screenshot batch checks that instead of patching inherited terrain.", "",
              "| Finding | Nearby settlement | Mismatch | Teleport |", "| --- | --- | --- | --- |"]
    lines += [f"| `{r['id'].replace('|', ' / ')}` | {r['nearest_settlement']['name']} ({r['nearest_settlement']['distance_units']} units) | {r.get('max_height_difference', r.get('max_weight_difference')):g} | `{r['command']}` |" for r in settlements]
    lines += ["", "## Reproduce", "", "```text", "python tools/fix/landscape.py", "python -m unittest discover -s tools/audit -p test_landscape_seams.py", "python -m unittest discover -s tools/audit -p test_landscape_fix.py", "python tools/upgrade/fixes.py check", 'python tools/audit/landscape_seams.py --reuse-export --out .scratch/landscape-fix/audit --overlay ".scratch/landscape-fix/mod/Elder Souls - Landscape Fixes.esp"', "python tools/audit/landscape_fix_report.py", "```", "",
             "## Deferred screenshots", "", "The runner never launches MO2 or Skyrim. It requires an already running, claimed main game slot. Run before and after in separate Classic sessions with the patch disabled and enabled respectively. Do not use Original as the before session. Use disposable saves. The runner teleports and sets noon and SkyrimClear weather without saving. It places the camera 192 units above the recorded terrain sample, 384 units south, at a fixed 18-degree pitch and zero yaw. Both phases use the same absolute coordinates, including the fixed location's post-repair ground height. It checks the camera position before capture. Height and camera positions are in screenshots.json. No screenshot runner execution occurred during this task.", "", "```text", "python tools/audit/landscape_screenshots.py --phase before", "python tools/audit/landscape_screenshots.py --phase before --execute --who LandscapeFix", "python tools/audit/landscape_screenshots.py --phase after --execute --who LandscapeFix", "```", "",
             "## Evidence", "", "- audit/report.json contains the complete overlaid audit and SHA-256 input pins.", "- classification.json retains every new finding and the confidence of its classification.", "- verification.json lists removed findings, exact changed heights, unchanged interior checks and the plugin hash.", "- screenshots.json defines one fixed location and five inherited settlement views.", "- tools/fix/landscape/plan.json pins all source plugins used by the builder.", "- Fix Root Causes chose the stale Dark Forests edge instead of reverting the updated Dragonborn neighbor.", "- Build the Lever produced the staging recipe, overlay audit, report generator and deferred screenshot runner.", "- Prove It Works compares the real exported plugin, interior samples and complete finding sets.", ""]
    lines += ["## Checks run", "", "checks.log records the scoped seam tests, the pinned-patch rebuild test and the fix ledger check.", ""]
    (args.out / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"removed": removed, "introduced": introduced, "worsened": worsened,
                      "classified": dict(Counter(r["classification"] for r in classifications)),
                      "report": seams.relative(args.out / "report.md")}, indent=2))


if __name__ == "__main__":
    main()
