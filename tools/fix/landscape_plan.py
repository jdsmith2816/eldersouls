"""Propose edge-only repairs under .scratch; never install or rewrite a reviewed plan."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/audit"))
import landscape_seams as seams
from landscape_records import HeightSnapshot, accessibility, records


def representable(values):
    for y in range(33):
        for x in range(33):
            before = values[y*33+x-1] if x else values[(y-1)*33] if y else values[0]
            delta = (values[y*33+x]-before)/8
            if abs(delta-round(delta)) > .0001 or not -128 <= delta <= 127:
                return False
    return True


def propose(snapshot, findings, threshold=8):
    coordinates = snapshot.coordinates()
    originals = {key: snapshot.full[c.land["key"]] for key,c in snapshot.cells.items() if c.land and c.land["key"] in snapshot.full}
    working = originals.copy()
    canonical = {}
    decisions, deferred = [], []

    def sharing(world, gx, gy):
        xs = (gx//32-1, gx//32) if gx % 32 == 0 else (gx//32,)
        ys = (gy//32-1, gy//32) if gy % 32 == 0 else (gy//32,)
        return [(cell.record["terrain_cell_key"] if "terrain_cell_key" in cell.record else cell.record["key"], gx-x*32, gy-y*32)
                for x in xs for y in ys if (cell := coordinates.get((world,x,y))) and cell.land and cell.land["key"] in snapshot.full]

    selected = [row for row in findings.values() if row["kind"] == "height" and row["max_height_difference"] >= threshold
                and row["accessibility"]["status"] == "reachable candidate"
                and (row["vanilla"] == "absent" or row["max_height_difference"] > row["vanilla_gap"])]
    for row in sorted(selected, key=lambda r: (-r["max_height_difference"], r["id"])):
        a, b = row["a"], row["b"]
        if a["terrain_world"] != row["world_key"] or b["terrain_world"] != row["world_key"]:
            deferred.append({"id": row["id"], "reason": "Inherited parent terrain is selected in its owning world only."})
            continue
        scores = [0,0]
        for i in row["vertices"]:
            ha, hb = originals[a["terrain_cell_key"]], originals[b["terrain_cell_key"]]
            ia, ib = (ha[i*33+31], hb[i*33+1]) if row["edge"] == "E" else (ha[31*33+i], hb[33+i])
            for side in (0,1):
                scores[side] += abs(ia-2*row["heights_" + ("a" if side == 0 else "b")][i]+ib)
        official = [i for i,side in enumerate((a,b)) if side["boundary_last_changed_by"] in seams.BASE_MASTERS]
        if len(official) != 1 and scores[0] == scores[1]:
            deferred.append({"id":row["id"],"gap":row["max_height_difference"],
                "reason":"Both existing sides have equal curvature cost. There is no evidence for choosing an authority."})
            continue
        choices = official if len(official) == 1 else sorted((0,1), key=lambda i: (scores[i], i))
        reason = "Preserve the current official-master edge; the other side is the non-official override." if len(official) == 1 else "Choose the existing side with the lower summed absolute cross-edge second difference; preserve both interiors. Area ownership and exposure remain inferred."
        accepted = False
        for choice in choices:
            source = (a,b)[choice]
            direction = row["edge"] if choice == 0 else {"E":"W", "N":"S"}[row["edge"]]
            assignments, updates = {}, {}
            for i in row["vertices"]:
                x,y = seams.DIRECTIONS[direction][i]
                gx,gy = source["cell"][0]*32+x, source["cell"][1]*32+y
                point = (row["world_key"], gx, gy)
                authority = canonical.get(point, (source["terrain_cell_key"], x, y, row["heights_" + ("a" if choice == 0 else "b")][i]))
                assignments[point] = authority
                for target,tx,ty in sharing(*point):
                    if target not in updates:
                        updates[target] = list(working[target])
                    values = updates[target]
                    values[ty*33+tx] = authority[3]
            if all(representable(values) for values in updates.values()):
                canonical.update(assignments)
                working.update(updates)
                decisions.append({"id": row["id"], "source_mod": row[("b" if choice == 0 else "a")]["boundary_last_changed_by"],
                    "source_cell": source["terrain_cell_key"], "gap": row["max_height_difference"],
                    "curvature_a_b": scores, "reason": reason if len(official) == 1 or scores[choice] == min(scores)
                    else "The smoother existing edge is unrepresentable; use the other existing edge without changing interiors. Area ownership and exposure remain inferred."})
                accepted = True
                break
        if not accepted:
            deferred.append({"id": row["id"], "gap": row["max_height_difference"], "reason": "Neither permitted authority can close the edge with signed-byte VHGT while preserving interior heights and prior shared-corner assignments."})
    stencil = ((0,0), (-1,0), (1,0), (0,-1), (0,1))
    affected = {(world,gx+dx,gy+dy) for world,gx,gy in canonical for dx,dy in stencil}
    bad = set()
    for world,gx,gy in affected:
        if not sharing(world,gx,gy):
            continue
        for dx,dy in stencil[1:]:
            copies = sharing(world,gx+dx,gy+dy)
            values = {working[key][y*33+x] for key,x,y in copies}
            if len(values) != 1:
                bad.add((world,gx+dx,gy+dy))
    if bad:
        rejected = []
        for decision in decisions:
            row = findings[decision["id"]]
            points = [(row["a"]["cell"][0]*32+x,row["a"]["cell"][1]*32+y)
                      for i in row["vertices"] for x,y in (seams.DIRECTIONS[row["edge"]][i],)]
            if any(world == row["world_key"] and abs(px-gx)+abs(py-gy) <= 2
                   for world,gx,gy in bad for px,py in points):
                rejected.append({"id":row["id"],"gap":row["max_height_difference"],
                    "reason":"Normal regeneration would cross a remaining height gap or missing terrain. Repairing that additional terrain is outside the selected reachable edge."})
        if not rejected:
            raise ValueError(f"Could not attribute an incomplete normal stencil: {sorted(bad)}")
        excluded = {row["id"] for row in rejected}
        retry = propose(snapshot,{key:row for key,row in findings.items() if key not in excluded},threshold)
        retry["deferred"].extend(rejected)
        return retry
    operations = defaultdict(list)
    normal_cells = set()
    for point, (source,sx,sy,value) in canonical.items():
        for target,tx,ty in sharing(*point):
            if originals[target][ty*33+tx] == value:
                continue
            corner = tx in (0,32) and ty in (0,32)
            def edge(x,y):
                if corner:
                    return ("S" if y == 0 else "N") + ("W" if x == 0 else "E")
                return "W" if x == 0 else "E" if x == 32 else "S" if y == 0 else "N"
            td,sd = edge(tx,ty),edge(sx,sy)
            operations["corner" if corner else "edge",point[0],source,target,sd,td].append(0 if corner else ty if tx in (0,32) else tx)
            target_cell = snapshot.cells[target]
            cx,cy = target_cell.record["x"],target_cell.record["y"]
            for dx in (-1,0,1):
                for dy in (-1,0,1):
                    neighbour = coordinates.get((point[0],cx+dx,cy+dy))
                    if neighbour and neighbour.land and neighbour.land["key"] in snapshot.full:
                        normal_cells.add(neighbour.record["key"])
    ops = [{"mode":mode,"world":world,"sourceCell":source,"targetCell":target,"sourceEdge":sd,"targetEdge":td,
            "vertices":sorted(set(indices))} for (mode,world,source,target,sd,td),indices in sorted(operations.items())]
    needed = {c for op in ops for c in (op["sourceCell"],op["targetCell"])} | normal_cells
    plugins = {h["plugin"] for key in needed for h in snapshot.cells[key].history}
    plugins.update(snapshot.cells[key].record["plugin"] for key in needed)
    plugins.update(snapshot.worlds[op["world"]]["plugin"] for op in ops)
    plugins = {name.casefold() for name in plugins}
    by_name = {Path(entry["path"]).name.casefold():entry for entry in snapshot.plugins}
    pending = list(plugins)
    while pending:
        name = pending.pop()
        header = next(records(ROOT / by_name[name]["path"], {b"TES4"}))[0]
        for tag,value in header.subs:
            if tag == b"MAST":
                master = value.rstrip(b"\0").decode("cp1252").casefold()
                if master not in plugins:
                    plugins.add(master)
                    pending.append(master)
    plan = {"schema":2,"reason":"Close representable above-water non-vanilla height gaps of at least eight units without moving interior vertices.",
        "inputs":[entry for entry in snapshot.plugins if Path(entry["path"]).name.casefold() in plugins],
        "regenerateNormals":True,"normalCells":sorted(normal_cells),"operations":ops,
        "findings":[row["id"] for row in decisions],"decisions":decisions,"deferred":deferred}
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit",type=Path,default=ROOT / ".scratch/landscape-gaps/audit.json")
    parser.add_argument("--out",type=Path,default=ROOT / ".scratch/landscape-gaps/proposed-plan.json")
    args = parser.parse_args()
    if not args.out.resolve().is_relative_to((ROOT / ".scratch").resolve()):
        parser.error("Proposals must remain under .scratch")
    audit = json.loads(args.audit.read_text(encoding="utf-8"))
    paths = [ROOT / row["path"] for row in audit["inputs"]]
    if any(seams.digest(path) != entry["sha256"] for path,entry in zip(paths,audit["inputs"])):
        raise ValueError("Audit inputs changed; rerun landscape_gaps.py --audit-only first")
    snapshot = HeightSnapshot().load_plugins(paths)
    plan = propose(snapshot, {row["id"]:row for row in audit["height_edges"]})
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(plan,indent=2),encoding="utf-8")
    print(json.dumps({"inputs":len(plan["inputs"]),"operations":len(plan["operations"]),"selected":len(plan["findings"]),"deferred":len(plan["deferred"]),"plan":seams.relative(args.out)},indent=2))


if __name__ == "__main__":
    main()
