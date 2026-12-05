"""List winning HUD owners in an MO2 profile and reject uncovered layout owners."""
from __future__ import annotations

import argparse
import hashlib
import json
from itertools import chain
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "reconstruct"))
sys.path.insert(0, str(HERE.parents[1] / "fix"))
from paths import MO2, GAME
from esp_edit import Plugin
from wjlib import BsaReader
from serana.pex import read_pex

COVERAGE = json.loads((HERE / "hud-coverage.json").read_text(encoding="utf-8"))

MOVIES = {
    "interface/hudmenu.swf": "Native clips, shared group and gold",
    "interface/exported/skyui/widgetloader.swf": "SkyUI content rectangle",
    "interface/ahzhudinfo.swf": "moreHUD panels and native enemy information",
    "interface/exported/ahzhudinfo.swf": "moreHUD panels and native enemy information",
    "interface/ahzmorehudinventory.swf": "Inventory-menu item information, not a HUD anchor",
    "interface/exported/ahzmorehudinventory.swf": "Inventory-menu item information, not a HUD anchor",
}
MOVIES.update({path: row["coverage"] for path, row in COVERAGE.items() if row["kind"] == "movie"})
PRESETS = {
    "skse/plugins/morehud/default.json": "moreHUD percentage anchors",
    "skse/plugins/fiss/lessintrusivehud2.xml": "Pinned native table; LIH writers are retired",
    "skse/plugins/fiss/amotusersettings.xml": "Pinned signet table; AMOT is retired",
}
PRESETS.update({path: row["coverage"] for path, row in COVERAGE.items() if row["kind"] == "preset"})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="Dev - Classic")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--staged", action="store_true", help="audit dist UI and MCM payloads in place of installed copies")
    args = parser.parse_args()
    audit = json.loads((HERE / "dist/build-audit.json").read_text(encoding="utf-8"))
    mcm_hashes = {path.lower(): digest for path, digest in audit["mcmArtifacts"].items()}
    profile = MO2 / "profiles" / args.profile
    mod_names = [line[1:] for line in (profile / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()
                 if line.startswith("+")]
    plugin_names = [line.lstrip("*") for line in (profile / "plugins.txt").read_text(encoding="utf-8-sig").splitlines()
                    if line.startswith("*") or line.lower() in {"skyrim.esm", "update.esm", "dawnguard.esm", "hearthfires.esm", "dragonborn.esm"}]
    plugin_names = list(dict.fromkeys(["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"] + plugin_names))
    enabled = {name.lower() for name in plugin_names}
    order = {name.lower(): index for index, name in enumerate(
        (profile / "loadorder.txt").read_text(encoding="utf-8-sig").splitlines())}
    loose, archives, readers = {}, [], []
    controlmaps, configured_control_paths = [], []
    staged = {"Elder Souls - UI": HERE / "dist", audit["mcmModName"]: HERE / "dist/mcm"} if args.staged else {}
    roots = [("overwrite", MO2 / "overwrite")] + [(name, staged.get(name, MO2 / "mods" / name)) for name in mod_names] + [("Stock Game", GAME / "Data")]
    for mod, root in roots:
        if not root.is_dir():
            raise ValueError(f"Enabled mod directory is missing: {root}")
        candidates = chain(root.iterdir(), *((root / name).rglob("*") for name in ("interface", "scripts", "SKSE")
                                            if (root / name).is_dir()))
        for path in candidates:
            if not path.is_file():
                continue
            relative = path.relative_to(root).as_posix().lower()
            if "controlmap" in relative and path.suffix.lower() == ".txt":
                controlmaps.append({"mod": mod, "path": relative, "archive": None,
                                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
            if path.suffix.lower() == ".ini":
                configured_control_paths.extend({"mod": mod, "path": relative, "setting": line}
                    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
                    if "controlmap" in line.lower() and ".txt" in line.lower())
            if path.suffix.lower() == ".bsa":
                stem = re.sub(r" - (textures|meshes|interface|animations|sounds|voices.*)$", "", path.stem, flags=re.I).lower()
                keys = [stem + suffix for suffix in (".esp", ".esm", ".esl")]
                active = next((key for key in keys if key in enabled), None)
                if active:
                    archives.append((order.get(active, -1), mod, path))
            elif path.suffix.lower() in {".swf", ".pex", ".psc", ".xml", ".json", ".ini", ".txt", ".esp", ".esm", ".esl"}:
                loose.setdefault(relative, (mod, path, None))
    winners = dict(loose)
    try:
        for _, mod, path in sorted(archives, key=lambda row: row[0], reverse=True):
            reader = BsaReader(path)
            readers.append(reader)
            for member in reader.files:
                relative = member.replace("\\", "/").lower()
                if "controlmap" in relative and relative.endswith(".txt"):
                    controlmaps.append({"mod": mod, "path": relative, "archive": path.name,
                                        "sha256": hashlib.sha256(reader.read(member)).hexdigest()})
                if Path(relative).suffix in {".swf", ".pex", ".psc", ".xml", ".json", ".ini", ".txt"}:
                    winners.setdefault(relative, (mod, path, (reader, member)))

        def data(provider):
            _, path, archive = provider
            return archive[0].read(archive[1]) if archive else path.read_bytes()

        rows, uncovered, scripts = [], [], {}

        def record(kind, relative, provider, coverage):
            mod, path, archive = provider
            pinned = COVERAGE.get(relative)
            if pinned and hashlib.sha256(data(provider)).hexdigest() != pinned["sha256"]:
                coverage = None
            row = {"kind": kind, "path": relative, "mod": mod,
                "provider": str(path) + ("::" + archive[1] if archive else ""), "coverage": coverage}
            rows.append(row)
            if coverage is None:
                uncovered.append(row)

        for relative, provider in sorted(winners.items()):
            if relative.endswith(".swf") and ("hud" in relative or "widget" in relative or relative in MOVIES):
                coverage = MOVIES.get(relative)
                if relative.startswith("interface/exported/widgets/"):
                    coverage = "SkyUI WidgetLoader protocol; registration points use the content rectangle"
                record("movie", relative, provider, coverage)
            if relative.endswith(".pex"):
                payload = data(provider)
                for name, obj in read_pex(payload).items():
                    scripts[name] = (obj, relative, provider, payload)
            if (relative.endswith((".xml", ".json", ".ini", ".txt")) and
                    ("/fiss/" in relative or "hud" in relative or "widget" in relative or relative in PRESETS)):
                payload = data(provider)
                if re.search(rb"hud|widget|amot|lih_|crosshair|healthbar", payload, re.I):
                    record("preset", relative, provider, PRESETS.get(relative))

        def widget(name, visited=None):
            if name == "ski_widgetbase":
                return True
            visited = set() if visited is None else visited
            if name in visited or name not in scripts:
                return False
            visited.add(name)
            return widget(scripts[name][0]["parent"].lower(), visited)

        widget_names = {name for name in scripts if widget(name)}
        for name in sorted(widget_names):
            _, relative, provider, _ = scripts[name]
            record("widget script", relative, provider, "SkyUI WidgetLoader protocol")
        for name, (obj, relative, provider, payload) in sorted(scripts.items()):
            if obj["parent"].lower() == "ski_configbase" and re.search(rb"hud|widget", payload, re.I):
                coverage = COVERAGE.get(relative, {}).get("coverage")
                if name in ("ski_configmenu", "sqm_menuscript"):
                    expected = mcm_hashes.get(relative.lower())
                    patched = provider[0] == audit["mcmModName"] and expected == hashlib.sha256(payload).hexdigest()
                    coverage = (("SkyUI fixed-layout active-effects options disabled" if name == "ski_configmenu"
                                 else "Souls Quick Menu independent fade option disabled") if patched else None)
                record("HUD MCM script", relative, provider, coverage)
        encoded = [name.encode("cp1252") for name in widget_names]
        for name in plugin_names:
            provider = loose.get(name.lower())
            if provider is None:
                raise ValueError(f"Enabled plugin is missing: {name}")
            plugin = Plugin(provider[1])
            for quest in plugin.records():
                if quest.type != "QUST":
                    continue
                payload = (quest.get(b"VMAD") or b"").lower()
                if any(script in payload for script in encoded):
                    record("widget quest", name.lower() + ":" + (quest.text(b"EDID") or f"{quest.fid:08X}"),
                        provider, "SkyUI widget scripts above; all use the patched loader")
        required = {path: (digest, "Elder Souls - UI") for path, digest in audit["artifacts"].items()}
        required.update({path: (digest, audit["mcmModName"]) for path, digest in mcm_hashes.items()})
        for relative, (digest, expected_mod) in required.items():
            if Path(relative).suffix not in {".swf", ".pex", ".esp", ".txt"}:
                continue
            provider = winners.get(relative.lower())
            if provider is None or provider[0] != expected_mod or hashlib.sha256(data(provider)).hexdigest() != digest:
                uncovered.append({"kind": "required winner", "path": relative,
                    "mod": provider[0] if provider else None, "coverage": None})
        for retired in ("LessIntrusiveHUD.esp", "WM_WidgetMod.esp", "AMatterOfTime.esp"):
            if retired.lower() in enabled:
                uncovered.append({"kind": "retired HUD owner", "path": retired, "coverage": None})
        custom_remaps = []
        for path in (GAME / "controlmap_custom.txt", GAME / "Data/controlmap_custom.txt",
                     MO2 / "overwrite/controlmap_custom.txt", profile / "controlmap_custom.txt"):
            if path.is_file():
                custom_remaps.append({"path": str(path.relative_to(MO2)),
                                     "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        control_winner = winners.get("interface/controls/pc/controlmap.txt")
        result = {"profile": args.profile, "staged": args.staged, "owners": rows, "uncovered": uncovered, "passed": not uncovered,
                  "controlmapProviders": controlmaps, "customControlPaths": configured_control_paths,
                  "customRemaps": custom_remaps,
                  "controlmapWinner": {"mod": control_winner[0],
                                      "sha256": hashlib.sha256(data(control_winner)).hexdigest()} if control_winner else None}
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps({"profile": args.profile, "owners": len(rows), "uncovered": uncovered, "passed": not uncovered}, indent=2))
        if uncovered:
            raise SystemExit(1)
    finally:
        for reader in readers:
            reader.close()


if __name__ == "__main__":
    main()
