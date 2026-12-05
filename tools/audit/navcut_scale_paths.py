"""Choose short connected NPC paths beside audited navmesh-tree candidates."""
from collections import deque
import gzip
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/audit"))
import tree_clipping as clipping


def main():
    out = ROOT / ".scratch/navcut-scale"
    with gzip.open(ROOT / ".scratch/clipping/record-snapshot.json.gz", "rt", encoding="utf-8") as stream:
        state = json.load(stream)
    audit = json.loads((ROOT / ".scratch/clipping/report.json").read_text())
    findings = [r for r in audit["findings"] if r["kind"] == "navmesh obstruction"]
    coordinates = clipping.coordinates(state)
    result = []
    for name, world, location in (("Tamriel crossing", "00003c:skyrim.esm", None),
                                  ("Solstheim crossing", "000800:dragonborn.esm", None),
                                  ("Riverwood town", "00003c:skyrim.esm", "Riverwood")):
        selected = None
        for finding in findings:
            if finding["worldspace"].casefold() != world or finding["trunk_radius_units"] > 128:
                continue
            if location and finding.get("location") != location:
                continue
            for hit in finding["navmesh_hits"]:
                mesh = state["nav"][hit["navmesh"]]
                triangles = np.asarray(mesh["triangles"])
                vertices = np.asarray(mesh["vertices"])
                centers = vertices[triangles[:, :3]].mean(axis=1)
                tree = np.asarray(finding["footprint_center"])
                radius = finding["trunk_radius_units"]+64
                allowed = set()
                for i, triangle in enumerate(triangles):
                    distance = np.linalg.norm(centers[i, :2]-tree[:2])
                    if triangle[6] & (8 | 0x200) or distance >= radius+400:
                        continue
                    ground = clipping.terrain_at(state, coordinates, mesh["world"], centers[i])
                    if ground is None or abs(centers[i, 2]-ground[0]) > 32:
                        continue
                    allowed.add(i)
                for start in sorted(allowed, key=lambda i: abs(np.linalg.norm(centers[i, :2]-tree[:2])-radius-100)):
                    if np.linalg.norm(centers[start, :2]-tree[:2]) < radius+32:
                        continue
                    parents = {start: None}
                    queue = deque([start])
                    while queue:
                        current = queue.popleft()
                        for side, neighbor in enumerate(triangles[current, 3:6]):
                            if (not triangles[current, 6] & (1 << side) and neighbor in allowed and neighbor not in parents
                                    and abs(centers[current, 2]-centers[neighbor, 2]) <= 24):
                                parents[int(neighbor)] = current
                                queue.append(int(neighbor))
                    def crosses(finish):
                        a, b = centers[start, :2], centers[finish, :2]
                        vector = b-a
                        fraction = float(np.dot(tree[:2]-a, vector)/np.dot(vector, vector))
                        gap = float(np.linalg.norm(a+np.clip(fraction, 0, 1)*vector-tree[:2]))
                        return 0.1 < fraction < 0.9 and gap <= finding["trunk_radius_units"]+16
                    finishes = [i for i in parents if 200 <= np.linalg.norm(centers[i, :2]-centers[start, :2]) <= 650
                                and abs(centers[i, 2]-centers[start, 2]) < 48
                                and np.linalg.norm(centers[i, :2]-tree[:2]) >= radius+32 and crosses(i)]
                    if not finishes:
                        continue
                    finish = min(finishes, key=lambda i: abs(np.linalg.norm(centers[i, :2]-centers[start, :2])-250))
                    route, current = [], finish
                    while current is not None:
                        route.append(current)
                        current = parents[current]
                    route.reverse()
                    selected = {"name": name, "world": world,
                                "grid": mesh["grid"], "navmesh": mesh["key"], "tree": finding["tree"],
                                "tree_position": finding["footprint_center"], "tree_radius": finding["trunk_radius_units"],
                                "start": (centers[start]+[0,0,4]).tolist(), "finish": (centers[finish]+[0,0,4]).tolist(),
                                "triangle_route": route, "centroid_route": centers[route].tolist(),
                                "scope": "Connected same-mesh route 200..650 units, ground height within 32; start-to-goal corridor intersects the candidate box footprint"}
                    break
                if selected:
                    break
            if selected:
                break
        if selected is None:
            raise RuntimeError(f"No short ground route found in {world}")
        result.append(selected)
    (out / "path-routes.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
