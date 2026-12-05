"""Write an offline curator page from a completed tree placement audit.

Run: python tools/audit/tree_review.py
The page does not approve anything and does not write approvals.json.
Its export is the file build reads when a curator saves it as approvals.json.
"""
from __future__ import annotations

import argparse
import base64
import html
import json
from pathlib import Path

from landscape_seams import ROOT
from tree_clipping import review_cases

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


def display_row(row, approval_list):
    return {"id": row.get("id"), "tree": row["tree"], "list": approval_list, "location": location_text(row),
            "tree_provider": row.get("tree_provider") or "", "other": other_text(row), "measure": measure(row),
            "confidence": row.get("confidence") or "", "kind": row.get("kind") or ""}


def page_model(report, frames, limit=LIMIT):
    findings = report["findings"]
    grouped = group_rows(findings)
    sections = []
    for name, title, approval_list in GROUPS:
        selected = review_cases(grouped[name], limit)
        sections.append({"id": name, "title": title, "total": len(grouped[name]), "list": approval_list,
                         "rows": [display_row(row, approval_list) for row in selected]})
    return {"schema": report.get("schema"), "counts": report.get("counts", {}), "inputs": report["inputs"],
            "sections": sections, "frames": frames, "limit": limit}


def load_frames(folder):
    frames = []
    if not folder.is_dir():
        return frames
    manifest_path = folder / "manifest.json"
    rows = []
    if manifest_path.is_file():
        rows = json.loads(manifest_path.read_text(encoding="utf-8")).get("rows", [])
    by_id = {row.get("id"): row for row in rows}
    for path in sorted(folder.glob("*.png")):
        row = by_id.get(path.stem, {})
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        frames.append({"id": path.stem, "caption": row.get("caption") or path.stem,
                       "src": f"data:image/png;base64,{encoded}"})
    return frames


def render_page(model):
    counts = html.escape(json.dumps(model["counts"], indent=2))
    frame_by_case = {frame.get("case"): frame for frame in model["frames"] if frame.get("case")}
    parts = ["""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Dark Forests placement review</title>
<style>
body { margin: 24px; font: 16px/1.4 Georgia, serif; color: #1c1915; background: #f6f3ee; }
h1, h2 { font-weight: normal; }
table { width: 100%; border-collapse: collapse; background: white; margin: 0 0 28px; }
th, td { text-align: left; vertical-align: top; padding: 8px; border-bottom: 1px solid #ddd; }
th { font: 13px sans-serif; letter-spacing: 0; }
img { max-width: 420px; height: auto; display: block; }
button { font: 16px sans-serif; padding: 8px 14px; }
.note { max-width: 70em; }
code { font-family: Consolas, monospace; }
</style>
</head>
<body>
<h1>Dark Forests placement review</h1>
<p class="note">Every checkbox starts unchecked. This page does not approve a reference and does not write a plugin. Save the export as <code>approvals.json</code> in the audit folder. <code>build</code> applies that file when it is present. Otherwise <code>build</code> reads the approved flags in the two list files. Rock, cliff, and fence clips stay in <code>report.md</code> and are not listed here.</p>
<p><button type="button" id="export">Export approvals.json</button> <span id="status">No approvals selected.</span></p>
<h2>Counts</h2>
<pre>""" + counts + "</pre>"]
    for section in model["sections"]:
        shown = len(section["rows"])
        parts.append(f"<h2>{html.escape(section['title'])}</h2>")
        parts.append(f"<p>{shown} of {section['total']} shown. These are the highest ranked unique trees. The checkbox selects a {html.escape(section['list'])} reference.</p>")
        if not section["rows"]:
            parts.append("<p>None in this group.</p>")
            continue
        parts.append("<table><thead><tr><th>Approve</th><th>Location</th><th>Tree</th><th>Other object</th><th>Measure</th><th>Confidence</th><th>Frame</th></tr></thead><tbody>")
        for row in section["rows"]:
            frame = frame_by_case.get(row["id"])
            image = f'<img src="{frame["src"]}" alt="{html.escape(frame["caption"])}">' if frame else ""
            parts.append("<tr>"
                         f'<td><input type="checkbox" data-list="{html.escape(section["list"])}" data-tree="{html.escape(row["tree"])}"></td>'
                         f"<td>{html.escape(row['location'])}</td>"
                         f"<td><code>{html.escape(row['tree'])}</code><br>{html.escape(row['tree_provider'])}</td>"
                         f"<td>{html.escape(row['other'])}</td>"
                         f"<td>{html.escape(row['measure'])}</td>"
                         f"<td>{html.escape(row['confidence'])}</td>"
                         f"<td>{image}</td></tr>")
        parts.append("</tbody></table>")
    parts.append("<h2>Captured frames</h2>")
    if not model["frames"]:
        parts.append("<p>No frames captured yet.</p>")
    for frame in model["frames"]:
        parts.append(f"<figure><img src=\"{frame['src']}\" alt=\"{html.escape(frame['caption'])}\"><figcaption>{html.escape(frame['caption'])}</figcaption></figure>")
    payload = json.dumps({"schema": model["schema"], "inputs": model["inputs"]}, ensure_ascii=False).replace("<", "\\u003c")
    parts.append("""<script>
const audit = """ + payload + """;
function selected(list) {
  return [...new Set([...document.querySelectorAll('input[data-list="' + list + '"]:checked')].map((box) => box.dataset.tree))];
}
function refresh() {
  const disable = selected("disable").length;
  const navcut = selected("navcut").length;
  document.getElementById("status").textContent = disable + " disable, " + navcut + " navcut selected. Nothing is written until export.";
}
document.addEventListener("change", (event) => {
  const box = event.target;
  if (!box.dataset || !box.dataset.tree) return;
  const other = box.dataset.list === "disable" ? "navcut" : "disable";
  for (const el of document.querySelectorAll("input[data-tree]")) {
    if (el.dataset.tree !== box.dataset.tree) continue;
    if (el.dataset.list === box.dataset.list) el.checked = box.checked;
    if (box.checked && el.dataset.list === other) el.checked = false;
  }
  refresh();
});
document.getElementById("export").addEventListener("click", () => {
  const payload = {schema: audit.schema, inputs: audit.inputs, disable: selected("disable"), navcut: selected("navcut")};
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], {type: "application/json"}));
  link.download = "approvals.json";
  link.click();
});
refresh();
</script>
</body>
</html>
""")
    return "\n".join(parts)


def attach_cases(frames, screenshots):
    by_id = {row["id"]: row.get("case") for row in screenshots.get("rows", [])}
    for frame in frames:
        frame["case"] = by_id.get(frame["id"])
        if not frame.get("caption") or frame["caption"] == frame["id"]:
            frame["caption"] = frame["id"]
    return frames


def write_review_page(out, limit=LIMIT):
    out = Path(out)
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    screenshots = json.loads((out / "screenshot-rows.json").read_text(encoding="utf-8")) if (out / "screenshot-rows.json").is_file() else {"rows": []}
    frames = attach_cases(load_frames(out / "frames"), screenshots)
    page = render_page(page_model(report, frames, limit))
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
