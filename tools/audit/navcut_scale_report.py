"""Append observed NAVCUT trial medians and ranges to the method report."""
import json
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / ".scratch/navcut-scale"


def main():
    records = [json.loads(p.read_text()) for p in sorted((OUT / "runs-v4").glob("*/metrics.json"))]
    measured = [r for r in records if r["repetition"] > 0]
    lines = ["## Observed results", "", "These are method-4 trials only, with VM Watch absent from each launch fingerprint. Earlier methods and pilot repetition zero are excluded. Timing summaries include completed trials only; crashes and incomplete attempts remain in the failure and exposure counts.", ""]
    coverage = json.loads((OUT / "coverage.json").read_text())
    lines += [f"B has {coverage['B_candidates']:,} boxes. C has {coverage['C_models']} passing models and {coverage['C_bases']} flagged bases.",
              f"C affects {coverage['C_all_placed_refs']:,} active placed references, including {coverage['C_exterior_refs']:,} exterior references. {coverage['C_flagged_base_refs']:,} have explicitly flagged bases.",
              f"C excludes {len(coverage['C_excluded_models'])} render-rejected models and {coverage['C_excluded_candidate_refs']:,} of B's candidates.", ""]
    lines += ["The numeric format is median [minimum, maximum], followed by the number of completed trials.", "", "| Metric | A | B | C |", "| --- | --- | --- | --- |"]
    def cell(values):
        return "not measured" if not values else f"{statistics.median(values):.3f} [{min(values):.3f}, {max(values):.3f}], n={len(values)}"
    metrics = [("Seed load, seconds", lambda r: r.get("seed_load_s")),
               ("Save, seconds", lambda r: r.get("save_s")),
               ("Save, MiB", lambda r: r.get("save_bytes", 0)/1048576 if "save_bytes" in r else None),
               ("Reload, seconds", lambda r: r.get("reload_s")),
               ("Town p50 frame, milliseconds", lambda r: r.get("town", {}).get("frames", {}).get("FrameTime", {}).get("p50")),
               ("Town p95 frame, milliseconds", lambda r: r.get("town", {}).get("frames", {}).get("FrameTime", {}).get("p95")),
               ("Town p99 frame, milliseconds", lambda r: r.get("town", {}).get("frames", {}).get("FrameTime", {}).get("p99")),
               ("Matched diagnostic lines", lambda r: r.get("warning_lines"))]
    for route in json.loads((OUT / "route.json").read_text()):
        name = route["name"]
        metrics.append((name+" load, seconds", lambda r, name=name: next((c["cell_load_s"] for c in r["cells"] if c["name"] == name), None)))
        for percentile in (50, 95, 99):
            metrics.append((f"{name} p{percentile} frame, milliseconds", lambda r, name=name, p=percentile: next((c["frames"]["FrameTime"][f"p{p}"] for c in r["cells"] if c["name"] == name), None)))
    for label in sorted({path["label"] for trial in measured for path in trial["pathing"]}):
        metrics.append((label+" successful request, seconds",
                        lambda trial, label=label: next((path["seconds"] for path in trial["pathing"] if path["label"] == label and path["completed"]), None)))
    comparisons = []
    for label, extract in metrics:
        values = {arm: [extract(r) for r in measured if r["arm"] == arm and r["status"] == "completed"] for arm in "ABC"}
        values = {arm: [v for v in rows if v is not None] for arm, rows in values.items()}
        lines.append("| "+" | ".join([label]+[cell(values[arm]) for arm in "ABC"])+" |")
        for arm in "BC":
            if min(len(values["A"]), len(values[arm])) < 5:
                continue
            delta = statistics.median(values[arm])-statistics.median(values["A"])
            noise = max(max(values[key])-min(values[key]) for key in ("A", arm))
            comparisons.append({"metric": label, "arm": arm, "median_delta": delta, "noise_range": noise,
                                "above_noise": abs(delta) > noise, "A_n": len(values["A"]), "arm_n": len(values[arm])})
    lines += ["", "Diagnostic matches include warning, error, failed, navcut, and navmesh text. Ordinary plugin-name or navmesh messages can match. The count is not an error count; inspect the retained lines before treating a difference as a failure."]
    lines += ["", "### Differences and observed noise", "",
              "Each difference is the arm median minus A. The noise floor is the larger full within-arm range. Differences are classified only after five completed trials on each side. A smaller difference is not separable from run-to-run noise. A difference above that floor still needs a mechanism and matching loaded-work evidence before attribution.",
              "", "| Metric | Arm | Median difference | Noise floor | Above noise |", "| --- | --- | --- | --- | --- |"]
    for comparison in comparisons:
        lines.append(f"| {comparison['metric']} | {comparison['arm']} | {comparison['median_delta']:+.3f} | {comparison['noise_range']:.3f} | {'yes' if comparison['above_noise'] else 'no'} |")
    (OUT / "differences.json").write_text(json.dumps(comparisons, indent=2), encoding="utf-8")
    lines += ["", "### Frame limiter counters", "",
              "These are medians and ranges across completed trials, not across individual frames. CPU equivalents count process CPU seconds per wall second over the capture. Frame CPU/GPU counters come from the dominant exact-PID swap chain.",
              "", "| Scene and counter | A | B | C |", "| --- | --- | --- | --- |"]
    for scene in ["town"]+[route["name"] for route in json.loads((OUT / "route.json").read_text())]:
        for counter, label in [("samples", "frame samples"), ("cpu_core_equivalents", "CPU equivalents"), ("system_cpu_percent", "machine CPU percent"),
                               ("CPUBusy", "CPU busy p50, ms"), ("CPUWait", "CPU wait p50, ms"),
                               ("GPUBusy", "GPU busy p50, ms"), ("GPUWait", "GPU wait p50, ms")]:
            cells = []
            for arm in "ABC":
                values = []
                for trial in measured:
                    if trial["arm"] != arm or trial["status"] != "completed":
                        continue
                    frames = trial.get("town", {}).get("frames", {}) if scene == "town" else next((c["frames"] for c in trial["cells"] if c["name"] == scene), {})
                    value = frames.get(counter)
                    if isinstance(value, dict):
                        value = value.get("p50")
                    if value is not None:
                        values.append(value)
                cells.append(cell(values))
            lines.append("| "+" | ".join([scene+" "+label]+cells)+" |")
    lines += ["", "### Cell-entry exposure and crash coverage", "",
              "These counts cover requested teleports, observed player-cell changes, and successful buffer-purge requests. They do not count every neighboring cell the engine attaches, prove detachment, or expose internal obstacle apply/remove events. Zero crashes over this finite, clustered workload does not establish a rare-crash rate.",
              "", "| Arm | Cell-move requests | Observed cell changes | Mine entries | Exterior entries | Completed purge requests | Save-load requests/completed | Mine result reloads |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for arm in "ABC":
        loads = [event for trial in measured if trial["arm"] == arm for event in trial.get("loads", [])]
        moves = [event for event in loads if event["kind"] == "cell"]
        changed = [event for event in moves if event["status"] == "completed" and event.get("changed_cell")]
        saves = [event for event in loads if event["kind"] == "save"]
        mine_reloads = [event for event in saves if event["status"] == "completed" and event["label"] == "reload"
                        and event["scene"].get("cell", {}).get("formId", "").casefold() == "0x000b6be6"]
        lines.append(f"| {arm} | {len(moves)} | {len(changed)} | {sum(event.get('stress_kind') == 'mine' for event in changed)} | {sum(event.get('stress_kind') == 'exterior' for event in changed)} | {sum(bool(event.get('purge_request_completed')) for event in moves)} | {len(saves)}/{sum(event['status'] == 'completed' for event in saves)} | {len(mine_reloads)} |")
    lines += ["", "### Failures and NPC routes", ""]
    for arm in "ABC":
        trials = [r for r in measured if r["arm"] == arm]
        paths = [p for r in trials for p in r["pathing"]]
        lines.append(f"{arm}: {len(trials)} attempted trials, {sum(r['status'] == 'completed' for r in trials)} completed; {sum(len(r.get('crashes', [])) for r in trials)} crash logs; {sum(p['completed'] for p in paths)}/{len(paths)} NPC routes completed; {sum(p['timed_out'] for p in paths)} timeouts; {sum(p['snag_episodes'] for p in paths)} snag episodes.")
        crashes = [crash for trial in trials for crash in trial.get("crash_details", [])]
        lines.append(f"- {sum(crash['navmesh_91078_66'] for crash in crashes)} crashes at Address Library 91078+0x66, SkyrimSE.exe+11C2F56.")
        for crash in crashes:
            lines.append(f"- Crash `{crash['module_offset']}` at `{crash['absolute_address']}`. Retained log `{crash['file']}`. `{crash['exception']}`")
        for label in sorted({p["label"] for p in paths}):
            values = [path["seconds"] for trial in trials if trial["status"] == "completed"
                      for path in trial["pathing"] if path["label"] == label and path["completed"]]
            failed = [p for p in paths if p["label"] == label and not p["completed"]]
            lines.append(f"- {label}: {cell(values)} seconds for successful route checks; {len(failed)} failed route checks.")
            for path in failed:
                lines.append(f"  - Failure after {path['seconds']:.3f} seconds at {path['final_distance']:.1f} units from the goal; native return `{path.get('returned')}`, package seen `{path.get('package_seen')}`, call error `{path.get('call_error')}`.")
        for trial in trials:
            if trial["status"] != "completed":
                lines.append(f"- Repetition {trial['repetition']} failed: `{trial.get('error')}`.")
    lines += ["", "### Interpretation", "", "Do not infer a count limit or choose a winner from incomplete trials. Read the CPU/GPU busy and wait counters, concurrent-game identities, per-run warnings, path traces, and loaded-reference records before attributing a difference. A frame gap below the full per-arm range is below the observed noise floor. Model rejection is an offline preservation finding, not a runtime cost measurement.", ""]
    path = OUT / "report.md"
    method = path.read_text().split("## Observed results")[0].rstrip()
    path.write_text(method+"\n\n"+"\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
