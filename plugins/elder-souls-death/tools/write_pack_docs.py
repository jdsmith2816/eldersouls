"""Write supported-mod pages and guide tables from shipped packs and entry coverage.

Run from any directory. --check reports stale outputs without changing files.
Public realm labels live in docs/pack-notes.json. Source records and special notes
are rendered only inside the closed spoiler block.
"""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
import re

PLUGIN = Path(__file__).resolve().parents[1]
ROOT = PLUGIN.parents[1]
SOURCE = "https://github.com/jdsmith2816/eldersouls/blob/main/"
BEGIN = "<!-- BEGIN GENERATED SUPPORTED MODS -->"
END = "<!-- END GENERATED SUPPORTED MODS -->"


def source(path: str) -> str:
    return SOURCE + path


def inline(text: str) -> str:
    """Render the code, emphasis, and links used by the reference inventories."""
    parts = re.split(r"(`[^`]+`|\[[^\]]+\]\([^)]+\)|\*\*[^*]+\*\*)", text)
    result = []
    for part in parts:
        if part.startswith("`"):
            result.append(f"<code>{html.escape(part[1:-1])}</code>")
        elif part.startswith("["):
            label, url = part[1:-1].split("](", 1)
            result.append(f'<a href="{html.escape(url, quote=True)}">{html.escape(label)}</a>')
        elif part.startswith("**"):
            result.append(f"<strong>{html.escape(part[2:-2])}</strong>")
        else:
            result.append(html.escape(part))
    return "".join(result)


def render(blocks: list[tuple], web: bool) -> str:
    lines = []
    for kind, value in blocks:
        if kind == "p":
            lines += [f"<p>{inline(value)}</p>" if web else value, ""]
        elif kind == "details":
            lines += ["<details>", "<summary>Spoilers and maintainer detail</summary>", ""]
        elif kind == "end-details":
            lines += ["</details>", ""]
        elif kind in ("h1", "h2", "h3"):
            anchor = re.sub(r"[^a-z0-9-]", "", value.lower().replace(" ", "-"))
            lines += [f'<{kind} id="{anchor}">{html.escape(value)}</{kind}>' if web
                      else f'{"#" * int(kind[1])} {value}', ""]
        elif kind == "table":
            headers, rows = value
            if web:
                lines += ['<div class="table-scroll" role="region" aria-label="Pack reference" tabindex="0">',
                          "<table><thead><tr>" + "".join(f"<th>{inline(x)}</th>" for x in headers)
                          + "</tr></thead><tbody>"]
                lines += ["<tr>" + "".join(f"<td>{inline(x)}</td>" for x in row) + "</tr>" for row in rows]
                lines += ["</tbody></table></div>", ""]
            else:
                lines += ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
                lines += ["| " + " | ".join(x.replace("|", "&#124;") for x in row) + " |" for row in rows]
                lines.append("")
    return "\n".join(lines)


def coverage() -> dict[str, list[tuple[str, str, str]]]:
    routes = {}
    key = None
    for line in (PLUGIN / "entry-coverage.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            key = line[3:]
            routes[key] = []
        elif key and line.startswith("| ") and not line.startswith("| Path |"):
            path, role, evidence = (part.strip() for part in line.strip("|").split("|"))
            routes[key].append((path, role, evidence))
    return routes


def handling(route: tuple[str, str, str], acknowledgements: set[str]) -> str:
    if route[1] == "Internal or return move":
        return "Already-warned internal travel"
    if route[1] == "Outside the guarded interval":
        return "No guarded entry at this stage"
    if route[1] == "Not a player move":
        return "No player entry"
    text = " ".join(route)
    if "forced-on-entry" in text.lower():
        return "After-arrival notice"
    if "acknowledgement" in text.lower() or any(name in text for name in acknowledgements):
        return "Acknowledgement before travel"
    if "pre-entry" in text.lower():
        return "Enter or Turn back"
    raise ValueError(f"Unclassified entry route: {text}")


def policy_text(domain: dict) -> str:
    if domain["quest_owned"]:
        return "The owning quest retains its recovery."
    if domain["classification"] == "Returnable":
        return "This domain does not block checkpoint respawn."
    if domain["classification"] == "Locked" or not domain["windows"]:
        return "Death reloads a save while you are in this realm. Your previous grave stays unchanged."
    return "Death reloads a save while a listed quest or locked-door window is active. Your previous grave stays unchanged."


def public_entry(route: tuple[str, str, str]) -> str:
    path, role, evidence = route
    if role == "Internal or return move":
        return "Travel within an already-warned realm"
    if "forced-on-entry" in evidence.lower():
        return "A forced transition"
    if ".OnEquipped" in path:
        return "An item interaction"
    if "XTEL" in evidence:
        return "A door or portal"
    if role == "First-entry door or player precursor":
        return "A door, portal, or scripted interaction"
    return "Scripted travel"


def documents() -> dict[Path, str]:
    packs = [json.loads(path.read_text(encoding="utf-8"))
             for path in sorted((PLUGIN / "packs").glob("*.json")) if path.stem != "core"]
    notes = json.loads((PLUGIN / "docs/pack-notes.json").read_text(encoding="utf-8"))
    if set(notes) != {pack["id"] for pack in packs}:
        raise ValueError("pack-notes.json must name exactly the shipped non-core packs")
    names = {row["key"]: row["name"] for row in json.loads(
        (ROOT / "tools/recreate/death/realm_policy.json").read_text(encoding="utf-8"))["domains"]}
    routes = coverage()
    acknowledgements = {path.stem for path in (PLUGIN / "scripts/patches").glob("*.patch")
                        if "+ESDeathEntry.Notify(" in path.read_text(encoding="utf-8")}
    guide = PLUGIN / "docs/index.html"
    style = re.search(r"<style>.*?</style>", guide.read_text(encoding="utf-8"), re.S).group()
    outputs = {}
    index_rows = []
    for pack in sorted(packs, key=lambda row: notes[row["id"]]["name"].casefold()):
        key = pack["id"]
        note = notes[key]
        pack_source = f"plugins/elder-souls-death/packs/{key}.json"
        nexus = f'https://www.nexusmods.com/skyrimspecialedition/mods/{note["nexus"]}' if note.get("nexus") else None
        public_realms = note.get("public_realms", {})
        if set(public_realms) != {domain["key"] for domain in pack["domains"]}:
            raise ValueError(f"Every realm in {key} needs an explicit spoiler-free public label")
        blocks = [("h1", note["name"]),
                  ("p", "[Elder Souls - Death guide](../index.html) · [Pack field reference](../packs.md)"),
                  ("p", f'Pack `{key}`. Required plugins: ' + ", ".join(f"`{x}`" for x in pack["requires"]) + ".")]
        if nexus:
            blocks.append(("p", f'[Mod on Nexus]({nexus})'))
        blocks += [("p", "Enter or Turn back is a choice before travel. An acknowledgement offers Continue only before travel. "
                    "An after-arrival notice offers Continue after travel and cannot cancel the journey. "
                    "Warnings are remembered after actual arrival. An unrecognized scripted route into an unwarned guarded realm retains the after-arrival notice.")]
        blocks += [("p", text) for text in note.get("public_notes", [])]
        blocks.append(("h2", "Realms and entry routes"))
        if not pack["domains"]:
            blocks.append(("p", "This pack defines no named realms and adds no realm-entry choice, acknowledgement, or arrival notice of its own."))
        public_rows = []
        for domain in pack["domains"]:
            inventory = routes[domain["key"]]
            entries = [row for row in inventory if row[1] not in {
                "Internal or return move", "Not a player move", "Outside the guarded interval"}] or inventory
            for route, warning in sorted({(public_entry(row), handling(row, acknowledgements)) for row in entries}):
                public_rows.append((public_realms[domain["key"]], route, warning))
        if public_rows:
            blocks.append(("table", (["Realm", "How you enter", "Warning"], public_rows)))
            blocks.append(("p", "Guarded deaths reload a save without changing your previous grave. Some realms are guarded only during a quest interval."))
        blocks.append(("details", None))
        blocks += [("h2", "Integration records"),
                   ("p", f'[Shipped pack JSON]({source(pack_source)}) defines the installed rules. '
                    f'[Entry coverage]({source("plugins/elder-souls-death/entry-coverage.md")}) records the reviewed routes. '
                    "These inventories describe coverage, not proof that every route passed a runtime test.")]
        if note.get("notes"):
            blocks.append(("h3", "Special rules"))
            blocks += [("p", text) for text in note["notes"]]
        if pack.get("optional"):
            blocks.append(("p", "Optional plugins recorded by the pack: " + ", ".join(f"`{x}`" for x in pack["optional"]) + "."))
        for domain in pack["domains"]:
            domain_key = domain["key"]
            inventory = routes[domain_key]
            entries = [row for row in inventory if row[1] not in {
                "Internal or return move", "Not a player move", "Outside the guarded interval"}] or inventory
            if not entries:
                raise ValueError(f"No entry inventory for {domain_key}")
            blocks += [("h3", names[domain_key]), ("p", f'Domain `{domain_key}`. {policy_text(domain)}')]
            forms = [(label, ", ".join(f"`{x}`" for x in domain[field]))
                     for field, label in (("worlds", "Worlds"), ("locations", "Locations and descendants"), ("cells", "Cells"))
                     if domain[field]]
            blocks.append(("table", (["Scope", "Records"], forms)))
            if domain["classification"] == "Conditional" and domain["windows"]:
                windows = [[f'`{json.dumps(window, sort_keys=True)}`'] for window in domain["windows"]]
                blocks.append(("table", (["Guard windows. Fields follow the pack reference."], windows)))
            entry_rows = [(path, handling(row, acknowledgements), evidence) for row in entries
                          for path, role, evidence in [row]]
            blocks.append(("table", (["Entry route", "Warning", "Evidence"], entry_rows)))
        rules = []
        for field, label in (("unsafe_cells", "Prison cells that block ordinary respawn"),
                             ("flag_allowlist", "Worlds exempt from the no-fast-travel-flag guard"),
                             ("ignored_targets", "Actors or bases excluded from kill-gold rewards")):
            if pack.get(field):
                rules.append((label, ", ".join(f"`{x}`" for x in pack[field])))
        for field, label in (("start_gates", "Initialization gates"), ("recovery_owners", "Quest recovery owners")):
            if pack.get(field):
                rules.append((label, " ".join(f'`{json.dumps(x, sort_keys=True)}`' for x in pack[field])))
        if rules:
            blocks += [("h2", "Other pack rules"), ("table", (["Rule", "Records"], rules)),
                       ("p", "A world-flag exception removes only that flag's respawn veto. Other realm, jail, and fast-travel guards still apply. "
                        "An unsafe-cell rule does not create an entry warning. Initialization gates delay startup, not travel.")]
        if not pack["domains"] and not rules:
            blocks.append(("p", "The JSON has no additional runtime policy rows. See the special rules for the accompanying integration records."))
        blocks.append(("h2", "Sources"))
        for path in note.get("sources", []):
            if not (ROOT / path.split("#", 1)[0]).is_file():
                raise ValueError(f"Missing note source: {path}")
            blocks.append(("p", f'[{path}]({source(path)})'))
        blocks.append(("p", "[Decisions and runtime limitations in issue #228](https://github.com/jdsmith2816/eldersouls/issues/228)."))
        blocks.append(("end-details", None))
        outputs[PLUGIN / f"docs/mods/{key}.md"] = render(blocks, False)
        outputs[PLUGIN / f"docs/mods/{key}.html"] = ("<!doctype html>\n<html lang=\"en\"><head>\n"
            '<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'<title>{html.escape(note["name"])} | Elder Souls - Death</title>\n{style}\n</head><body>\n'
            '<a class="skip" href="#guide">Skip to the guide</a><div class="layout">\n'
            '<nav aria-label="Contents"><p>Elder Souls - Death</p><ul>'
            '<li><a href="../index.html#supported-mods">Supported mods</a></li>'
            '<li><a href="#realms-and-entry-routes">Realms and entry routes</a></li></ul></nav>\n'
            '<main id="guide" tabindex="-1">\n' + render(blocks, True) + '</main></div></body></html>\n')
        scope = f'{len(pack["domains"])} named realm' + ("s" if len(pack["domains"]) != 1 else "") if pack["domains"] else "No named realms"
        scope += ". " + "; ".join(label for label, _ in rules) + "." if rules else "."
        index_rows.append((key, note["name"], nexus, scope))
    for path, web, prefix in ((PLUGIN / "README.md", False, "docs/mods/"), (guide, True, "mods/")):
        rows = [(f'[{name}]({prefix}{key}.{"html" if web else "md"})'
                 + (f' · [Nexus]({nexus})' if nexus else ""), scope)
                for key, name, nexus, scope in index_rows]
        table = render([("table", (["Mod and integration notes", "Pack scope"], rows))], web)
        text = path.read_text(encoding="utf-8")
        before, tail = text.split(BEGIN, 1)
        _, after = tail.split(END, 1)
        outputs[path] = before + BEGIN + "\n" + table + END + after
    return outputs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if generated pages or guide tables are stale")
    args = parser.parse_args()
    outputs = documents()
    stale = [path for path, text in outputs.items() if not path.is_file() or path.read_text(encoding="utf-8") != text]
    expected_pages = {path for path in outputs if path.parent == PLUGIN / "docs/mods"}
    obsolete = set((PLUGIN / "docs/mods").glob("*.md")) | set((PLUGIN / "docs/mods").glob("*.html"))
    obsolete -= expected_pages
    if args.check:
        for path in sorted(set(stale) | obsolete):
            print(f"Stale pack documentation: {path.relative_to(ROOT).as_posix()}")
        if stale or obsolete:
            return 1
        print("Pack documentation is current.")
    else:
        for path in stale:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(outputs[path], encoding="utf-8", newline="\n")
        for path in obsolete:
            path.unlink()
        print("Wrote pack documentation and Supported mods tables.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
