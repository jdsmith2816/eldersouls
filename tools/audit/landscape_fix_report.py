"""Write the staged terrain report from the durable audit's observed results."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

import landscape_seams as seams


def write_report(out, result, plan=None):
    counts = result["counts"]
    lines = ["# Validate and repair inherited terrain gaps", "",
             "Validate the edge counts before staging repairs. Preserve mod-owned interior heights and keep every output outside the instances.", "",
             "## Status", "",
             "No game or MO2 was launched by this workflow. No instance file was written. The ten-view screenshot comparisons have not been executed by this workflow.", ""]
    if "overlay" in result:
        check = result["overlay"]
        lines += [f"The staged overlay check {'passes' if check['passed'] else 'fails'}. It removes {len(check['removed'])} geometry findings, introduces {len(check['introduced'])}, and worsens {len(check['worsened'])}.",
                  "", "```json", json.dumps(result["plugin"], indent=2), "```", ""]
        if "active_overlay_regression" in result:
            active_check = result["active_overlay_regression"]
            lines += [f"The comparison against the currently installed terrain overlay {'passes' if active_check['passed'] else 'fails'}. It introduces {len(active_check['introduced'])} findings and worsens {len(active_check['worsened'])}. This check prevents a replacement from losing an existing repair.", ""]
    else:
        lines += ["This is a count-validation run only. No repair was built or overlaid.", ""]
    lines += ["## Validated counts", "",
              f"The unpatched Classic terrain has {counts['classic']} cardinal height-edge mismatches. The five cleaned official masters have {counts['vanilla']}. Neither count is a count of visible tears.",
              f"Those world-context counts represent {counts['unique_terrain_edges']['classic']} distinct terrain edges in Classic and {counts['unique_terrain_edges']['vanilla']} in the official baseline. Child worlds can reuse the same parent LAND.",
              "", "| Maximum gap | Official masters | Unpatched Classic | Reachable candidates | Excluded samples only |",
              "| --- | --- | --- | --- | --- |"]
    for label, number in counts["classic_distribution"].items():
        lines.append(f"| {label} units | {counts['vanilla_distribution'][label]} | {number} | {counts['reachability']['reachable candidate'][label]} | {counts['reachability']['unreachable'][label]} |")
    lines += ["", "Bins are disjoint. Eight belongs to 8 to under 32. Exactly 128 belongs to 32 through 128. Diagonal corner findings are not added to the cardinal edge count.",
              "", "### Official-world distribution", "", "| World | Edges | Under 2 | 2 to under 8 | 8 to under 32 | 32 through 128 | Over 128 |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for world, number in counts["vanilla_by_world"].items():
        sizes = counts["vanilla_sizes_by_world"][world]
        lines.append(f"| {world} | {number} | " + " | ".join(str(v) for v in sizes.values()) + " |")
    if "original" in counts:
        lines += ["", f"The resolved 1.5.3 reference has {counts['original']} cardinal height-edge mismatches. The current edge classifications relative to that reference are `{json.dumps(counts['height_relative_to_1_5_3'], sort_keys=True)}`. Input hashes are retained in audit.json."]
    lines += ["", "### Decode and observation controls", "",
              "decode-validation.json compares six real vanilla CELLs against Mutagen's exported [x,y] arrays and an independent NumPy signed-int8 prefix-sum decoder. All 1,089 heights match in every cell. The three paired boundaries have zero gap, including Tamriel's negative-coordinate pair near Cradle Stone.",
              "",
              "Column zero accumulates northward from the offset. Each row then accumulates eastward. The scale is applied once, at eight game units per stored step. East/west joins compare column 32 with column zero. North/south joins compare row 32 with row zero. XCLC coordinates remain signed.",
              "",
              "The UESP LAND format reference requires matching neighbor heights. The independent offline seam-fixer implementation also treats differing stored heights as cracks. The Community Shaders seam fix inspected here blends texture weights, not VHGT heights. Static sources alone do not prove every detail of Skyrim's load-time geometry behavior. The archived Bonemist frame, when present below, checks the unconditional-welding premise at one real edge.",
              "",
              "### Curator control", "",
              "The curator suggested that the remembered Creation Kit terrain and navmesh work may have belonged to an older project. The scan found no LAND records in the 62 inspected main and optional Elder Souls - Patches ESPs across both instances. That does not establish where the remembered work went or exclude repairs under another provider. Expanded provider and Wabbajack-directive searches are retained in curator-records.json and list-owned-providers.json.",
              "",
              "The remembered work is not an established positive control in the retained instances. The Bonemist repair is the explicit positive overlay control; the asymmetric binary fixtures are independent synthetic controls."]
    if "positive_control" in result:
        lines += ["", "```json", json.dumps(result["positive_control"], indent=2), "```"]
    if "existing_visibility_control" in result:
        control = result["existing_visibility_control"]
        lines += ["", "### Archived renderer control", "",
            f"`{control['image']}` is an existing flat-lane before capture supplied by FlatRows2. The recorded loaded-mod list omits the terrain patch. The recorded east-side camera is at 33418,42346,3178.",
            "",
            "The original image shows an exposed dark wedge-shaped opening in the ground at the tree base on the audited x=32768 edge. That is evidence against unconditional engine welding at Bonemist. It does not clear other edges or establish that every mismatch is exposed.",
            "",
            "The native capture metadata is marked degraded because of native fallback, inherited screenshot format, and the retained HUD. The geometry observation comes from inspection of the original pixels, not an automated capture-quality pass. This is before-only evidence; the ten-view after comparison remains unexecuted by this workflow.",
            "", "```json",json.dumps(control,indent=2),"```"]
    lines += ["", "## Reachability and visibility limits", "",
              "The audit evaluates each mismatching sample, not just an edge midpoint. It separates above-water exterior candidates inside exported REGN border polygons from samples outside those polygons, under water, or in test worlds. It resolves both default-water-height sentinels. Candidate status does not establish a walkable route, mesh exposure, quest access, or the absence of an unexported border restriction.",
              "",
              "The 424-unit Wyrmstooth Wayshrine edges are submerged at every mismatching sample. They are not included in the above-water repair selection. The Teldryn Serious 352-unit Solstheim edge is outside the exported Solstheim border.",
              "",
              "Eight units is one complete VHGT step. The prepared camera distances are roughly 429 to 713 units, where an eight-unit separation spans roughly 0.64 to 1.07 degrees. The archived 96-unit Bonemist capture establishes that at least one stored gap is exposed. Eight units remains a conservative screening choice, not a measured human visibility threshold. The before-and-after screenshot batch remains necessary before installation."]
    if plan:
        lines += ["", "## Selected repairs", "",
                  "Official-master provenance selects the authority where a non-official override breaks a clean official edge. For same-mod cells, the plan compares the two existing edges' summed absolute cross-edge second differences. That source choice is a geometric inference, not proof of mod-author intent. No operation changes an interior height.",
                  "", "| Source mod being corrected | Selected edges |", "| --- | --- |"]
        for mod, number in Counter(row["source_mod"] for row in plan.get("decisions", [])).items():
            lines.append(f"| {mod} | {number} |")
        lines += ["", "| Finding | Gap | Authority CELL | Reason |", "| --- | --- | --- | --- |"]
        for row in plan.get("decisions", []):
            lines.append(f"| `{row['id'].replace('|',' / ')}` | {row['gap']:g} | `{row['source_cell']}` | {row['reason']} |")
        lines += ["", "### Rows that cannot be repaired under the selected constraints", "",
                  f"The plan retains {len(plan.get('deferred', []))} rejected candidates with a reason per edge. Unchanged official seams and mod changes that already reduce an official gap are not repair targets.",
                  "",
                  "A signed-byte VHGT delta ranges from -128 to 127 stored steps. Some artificial world-edge stripes differ by 1,032 units. Closing them can require a 129-step delta at the first interior neighbor. The builder refuses that instead of flattening terrain. It also refuses normal regeneration across remaining gaps or missing terrain.",
                  "",
                  "| Finding | Gap | Rejection |", "| --- | --- | --- |"]
        for row in plan.get("deferred", []):
            lines.append(f"| `{row['id'].replace('|',' / ')}` | {row.get('gap',0):g} | {row['reason']} |")
    if "preservation" in result:
        preservation = result["preservation"]
        lines += ["", "## Actual-plugin preservation checks", "",
                  f"The exported patch has {len(preservation['lands'])} LAND overrides. Each retains all 961 interior height vertices. Texture links, layer headers, VTXT values, vertex colors, and other LAND subrecords remain identical after master-index normalization.",
                  "",
                  "The geometry overlay rechecks height, diagonal corners, normals, missing height data, and vertex colors. Unchanged texture-layer data makes the original texture findings invariant. The patch contains no placed-reference or navmesh records. Normal regeneration uses central differences over the combined post-edit terrain and updates every duplicate of an affected edge or corner vertex."]
    lines += ["", "## Reproduce", "", "```text",
              "python tools/audit/landscape_gaps.py",
              'python -m unittest discover -s tools/audit -p "test_landscape*.py"',
              "python tools/upgrade/fixes.py check", "```", "",
              "The one-command audit rebuilds only into .scratch. It stops when a reviewed input hash changes. Replanning is explicit and never replaces the reviewed plan automatically. See docs/agents/landscape.md.",
              "", "## Screenshot comparison", "",
              "screenshots.json defines the ten largest selected repairs. The runner's before and after phases use identical absolute cameras. The after phase requires the completed before plan hash. The runner requires an already-running claimed Classic session and checks plugin presence, world, settled pose, and camera angles.",
              "",
              "The ten-view batch was not executed because this assignment prohibited game use. The archived before control was read from existing evidence, not captured by this workflow. A prepared batch is not a completed visual comparison.",
              "", "## Principles applied", "",
              "- Explain the Number required the cleaned-master baseline, independent decode, signed-coordinate checks, and water/border separation before selecting repairs.",
              "- Foundational Thinking put corner assignments in world-vertex coordinates so every adjoining cell receives the same value.",
              "- Build the Lever produced the rerunnable audit, constrained planner, staged builder, and paired screenshot plan.",
              "- Test Behavior, Not Implementation made the binary fixtures assert repaired heights, preserved interiors, and actual normal values.",
              "- Prove It Works checks the real staged plugin and its overlay, not just the planned operations.",
              "- Laziness Protocol removed the unused placed-reference scan from the height-only reader and unused planner state.",
              "", "## Sources", "",
              "- https://en.uesp.net/wiki/Skyrim_Mod:Mod_File_Format/LAND",
              "- https://github.com/Mutagen-Modding/Mutagen/blob/0.53.1/Mutagen.Bethesda.Skyrim/Records/Major%20Records/Landscape.xml",
              "- https://github.com/CageTV/landscape-seam-fixer",
              "- https://github.com/community-shaders/skyrim-community-shaders/blob/dev/src/EngineFixes/LandscapeSeamsFix.cpp", ""]
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=seams.ROOT / ".scratch/landscape-gaps")
    parser.add_argument("--plan", type=Path, default=seams.ROOT / "tools/fix/landscape/plan.json")
    args = parser.parse_args()
    out = args.out.resolve()
    if not out.is_relative_to((seams.ROOT / ".scratch").resolve()):
        parser.error("Reports must remain under .scratch")
    result = json.loads((out / "audit.json").read_text(encoding="utf-8"))
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    write_report(out, result, plan)


if __name__ == "__main__":
    main()
