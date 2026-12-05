"""Classify each entry-review capture by the game state its entry shader needs.

The native shader attaches only while the controller's EntryWarningDomain (gate bindings marked
prospective: ScriptedEntryWarningDomain) returns a domain >= 0 for the entry's resolved destination,
with the player standing at the entry, which is where the entry-shaders row puts them. This mirrors
EntryWarnings.cpp (Resolve, MayEnterDomain, Query), ElderSouls_DeathScript's two warning functions,
and the generated ElderSouls_Death_RealmPolicy predicates, and evaluates them for ES228_Base and for
every `window` fixture (its console setstage/startquest steps plus the quest and lock facts its
`verify` checks prove after reload).

Offline approximations: a place's domains come from its cell, world and the cell's location chain
(the game also reads the reference's own current location); no domain token is warned in a fixture
save; a quest that a fixture does not touch is unstarted (stage 0, no stage done); a policy door
starts locked exactly when its winning record carries XLOC.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import struct
import zlib

try:
    import orjson
except ImportError:
    orjson = None

ROOT = Path(__file__).resolve().parents[3]
PLUGIN = ROOT / "plugins/elder-souls-death"
OUT = ROOT / ".scratch/death-fix/batch-prep"
ATOM = re.compile(r"\(ESDeathNative\.FormAt\(Forms, (\d+)\) as (\w+)\)\.(GetStageDone|IsRunning|IsLocked)\((\d*)\)")
SCRIPTED_KINDS = {"book", "precursor"}  # runtime_tests.py picks the controller query by catalogue kind
STATUSES = ("guarded-from-base", "needs-window", "initially-disabled", "same-domain-source", "no-destination")


def load_json(path: Path):
    data = path.read_bytes()
    return orjson.loads(data) if orjson else json.loads(data)


def identity(plugin: str, local: str) -> str:
    return f"{plugin}:{int(local, 16):06X}"


def starts_locked(plugin: dict, form: str) -> bool:
    """Whether the winning record of a placed door carries XLOC, the lock it starts the game with."""
    origin, local = form.rsplit(":", 1)
    index = plugin["masters"].index(origin) if origin != plugin["name"] else len(plugin["masters"])
    wanted = index << 24 | int(local, 16)
    data = (ROOT / plugin["path"]).read_bytes()
    position = 0
    while position < len(data):
        if data[position:position + 4] == b"GRUP":
            position += 24
            continue
        size, flags, form_id = struct.unpack_from("<III", data, position + 4)
        if form_id == wanted:
            body = data[position + 24:position + 24 + size]
            body = zlib.decompress(body[4:]) if flags & 0x40000 else body
            offset = 0
            while offset < len(body):
                if body[offset:offset + 4] == b"XLOC":
                    return True
                offset += 6 + struct.unpack_from("<H", body, offset + 4)[0]
            return False
        position += 24 + size
    raise ValueError(f"{form} is not in {plugin['name']}")


# Generated policy ---------------------------------------------------------------------------------
def predicate(text: str, forms: list[dict]):
    """Parse one generated DomainBlocked expression into a tuple tree over quest stages, running and door locks."""
    leaves = []

    def leaf(match):
        index, kind, method, argument = int(match[1]), match[2], match[3], match[4]
        if forms[index]["type"] != kind:
            raise ValueError(f"Pool form {index} is {forms[index]['type']}; the policy reads it as {kind}")
        leaves.append({"GetStageDone": ("done", forms[index]["id"], int(argument or 0)),
                       "IsRunning": ("running", forms[index]["id"]),
                       "IsLocked": ("locked", forms[index]["id"])}[method])
        return f"leaf_{len(leaves) - 1}"

    python = ATOM.sub(leaf, text).replace("&&", " and ").replace("||", " or ").replace("!", " not ")
    python = re.sub(r"\btrue\b", "True", re.sub(r"\bfalse\b", "False", python))

    def build(node):
        if isinstance(node, ast.BoolOp):
            return ("and" if isinstance(node.op, ast.And) else "or", [build(value) for value in node.values])
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return ("not", build(node.operand))
        if isinstance(node, ast.Constant) and isinstance(node.value, bool):
            return ("const", node.value)
        if isinstance(node, ast.Name) and node.id.startswith("leaf_"):
            return leaves[int(node.id[5:])]
        raise ValueError(f"Unexpected policy expression: {text}")

    return build(ast.parse(python.strip(), mode="eval").body)


def function_cases(source: str, name: str) -> dict[int, str]:
    body = re.search(rf"Function {name}\(Int domain\)\n(.*?)\nEndFunction", source, re.S)[1]
    return {int(index): value.strip() for index, value in re.findall(r"If domain == (\d+)\s+Return (.+?)\n\s+EndIf", body)}


def leaves_of(node):
    if node[0] in ("and", "or"):
        return [leaf for child in node[1] for leaf in leaves_of(child)]
    if node[0] == "not":
        return leaves_of(node[1])
    return [] if node[0] == "const" else [node]


# Game state ------------------------------------------------------------------------------------------
@dataclass
class State:
    """Quest and door state a save holds; an absent quest is unstarted (stage 0, nothing done)."""
    locked: dict[str, bool]
    done: dict[str, set[int]] = field(default_factory=dict)
    stage: dict[str, int] = field(default_factory=dict)
    running: set[str] = field(default_factory=set)
    every_domain_blocked: bool = False  # the upper bound: every window open at once

    def set_stage(self, quest: str, stage: int):
        self.running.add(quest)
        self.done.setdefault(quest, set()).add(stage)
        self.stage[quest] = stage

    def holds(self, node) -> bool:
        kind = node[0]
        if kind == "const":
            return node[1]
        if kind in ("and", "or"):
            values = (self.holds(child) for child in node[1])
            return all(values) if kind == "and" else any(values)
        if kind == "not":
            return not self.holds(node[1])
        if kind == "done":
            return node[2] in self.done.get(node[1], ())
        if kind == "running":
            return node[1] in self.running
        return self.locked[node[1]]


# Model -------------------------------------------------------------------------------------------------
def load_packs():
    """Domain slots, priority rank, spatial forms and gates from the native pack JSON."""
    domains = []
    seen = set()
    gates = {}
    for path in sorted((PLUGIN / "packs").glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        for domain in document["domains"]:
            if domain["key"] in seen:
                raise ValueError(f"Duplicate domain key {domain['key']}")
            seen.add(domain["key"])
            domains.append(domain)
        for gate in document["gates"]:
            gates[gate["trigger"]] = {
                "destination": gate["destination"], "prospective": gate["prospective"], "quest": gate.get("quest"),
                "first": gate["first_stage"], "end": gate["end_stage"], "intercept": gate["intercept"],
                "shader": gate["kind"].title(),
            }
    rank = []
    forms = {}
    for domain in sorted(domains, key=lambda row: (-row["priority"], row["index"])):
        for form in [*domain["worlds"], *domain["locations"], *domain["cells"]]:
            if domain["index"] not in rank:
                rank.append(domain["index"])
            forms.setdefault(form, set()).add(domain["index"])
    table = json.loads((ROOT / "tools/recreate/death/domain_slots.json").read_text(encoding="utf-8"))
    keys = [entry for entry in table["domains"] if isinstance(entry, str)]
    if {domain["key"] for domain in domains} != set(keys):
        raise ValueError("Pack domain keys differ from the live slot order")
    return keys, rank, forms, gates


class Model:
    def __init__(self, policy_path: Path, policy_source: Path, audit: Path):
        self.catalogue = json.loads((PLUGIN / "entry-review.json").read_text(encoding="utf-8"))
        policy = json.loads(policy_path.read_text(encoding="utf-8"))
        self.keys, self.rank, self.forms_by_domain, self.gates = load_packs()
        if self.keys != [entry for entry in json.loads((ROOT / "tools/recreate/death/domain_slots.json").read_text(encoding="utf-8"))["domains"] if isinstance(entry, str)]:
            raise ValueError("Pack domain keys differ from the live slot order")
        self.policy = policy["domains"]
        source = policy_source.read_text(encoding="utf-8")
        forms = json.loads((policy_source.parent / "realm-records.json").read_text(encoding="utf-8"))["forms"]
        self.blocked_text = function_cases(source, "DomainBlocked")
        self.blocked = {index: predicate(text, forms) for index, text in self.blocked_text.items()}
        self.quest_recovery = {index for index, text in function_cases(source, "QuestRecoveryDomain").items() if text == "true"}
        if sorted(self.blocked) != list(range(len(self.keys))):
            raise ValueError("The generated DomainBlocked does not cover every live domain slot")

        cache = load_json(audit / "scan-cache.json")
        self.records, self.doors = cache["records"], cache["doors"]
        references = load_json(audit / "references.json")
        wanted = {entry[key] for entry in self.catalogue["entries"] for key in ("reference", "destination")}
        wanted |= {gate["destination"] for gate in self.gates.values()}
        self.references = {key: references[key] for key in wanted if key in references}
        for key in list(self.references):
            target = self.target(key)
            if target in references:
                self.references[target] = references[target]
        self.quests = {record["edid"].casefold(): key for key, record in self.records.items()
                       if record.get("type") == "QUST" and record.get("edid")}
        plugins = {plugin["name"]: plugin for plugin in cache["plugins"]}
        doors = {leaf[1] for node in self.blocked.values() for leaf in leaves_of(node) if leaf[0] == "locked"}
        self.initial_locks = {door: starts_locked(plugins[references[door]["winner"]], door) for door in sorted(doors)}

    def edid(self, form: str | None) -> str:
        return (self.records.get(form) or {}).get("edid") or str(form)

    def form(self, value: str) -> str:
        """A fixture identity ("Plugin.esp:LOCAL", "${Plugin.esp:LOCAL}", "edid:Name" or a quest EditorID) as Plugin:LOCAL."""
        value = re.sub(r"^\$\{(.+)\}$", r"\1", value).removeprefix("edid:")
        match = re.fullmatch(r"(.+\.es[mpl]):([0-9A-Fa-f]{1,8})", value)
        return identity(match[1], match[2]) if match else self.quests[value.casefold()]

    def target(self, reference: str) -> str | None:
        return (self.references.get(reference) or {}).get("target") or (self.doors.get(reference) or {}).get("target")

    def gate(self, reference: str):
        return self.gates.get(reference) or self.gates.get((self.references.get(reference) or {}).get("base"))

    def domains_at(self, reference: str | None) -> list[int]:
        """ESDeathNative.DomainsAt: every domain holding the place, highest priority first."""
        ref = self.references.get(reference) if reference else None
        if not ref:
            return []
        cell = self.records.get(ref.get("cell"), {})
        forms = [ref.get("cell"), ref.get("world") or cell.get("world")]
        location, seen = cell.get("XLCN"), set()
        while location and location not in seen and len(seen) < 32:
            seen.add(location)
            forms.append(location)
            location = self.records.get(location, {}).get("PNAM")
        found = set().union(*(self.forms_by_domain.get(form, set()) for form in forms if form))
        return [domain for domain in self.rank if domain in found]

    def is_blocked(self, domain: int, state: State) -> bool:
        return state.every_domain_blocked or state.holds(self.blocked[domain])

    def policy_entry_domain(self, candidates: list[int], state: State) -> int:
        """ElderSouls_Death_RealmPolicy.EntryWarningDomain over DomainsAt candidates."""
        if candidates and candidates[0] in self.quest_recovery:
            return candidates[0]
        return next((domain for domain in candidates if self.is_blocked(domain, state)), -1)

    def warning_domain(self, query: str, destination: str, source: str, state: State) -> int:
        """The controller's EntryWarningDomain or ScriptedEntryWarningDomain with the player at `source`, nothing warned."""
        candidates, player = self.domains_at(destination), self.domains_at(source)
        if query == "ScriptedEntryWarningDomain":
            domain = candidates[0] if candidates else -1
            if domain >= 0 and player and player[0] == domain and self.is_blocked(domain, state):
                return -1
            return domain
        domain = self.policy_entry_domain(candidates, state)
        return -1 if domain == self.policy_entry_domain(player, state) else domain

    def resolve(self, reference: str, state: State):
        """EntryWarnings.cpp Resolve(reference, false) and MayEnterDomain: (destination, query) or (None, None)."""
        gate = self.gate(reference)
        if gate and (not gate["quest"] or gate["first"] <= state.stage.get(gate["quest"], 0) < gate["end"]):
            return gate["destination"], "ScriptedEntryWarningDomain" if gate["prospective"] else "EntryWarningDomain"
        target = self.target(reference)
        return (target, "EntryWarningDomain") if target and self.domains_at(target) else (None, None)

    def shader_domain(self, entry: dict, state: State) -> int:
        destination, query = self.resolve(entry["reference"], state)
        return self.warning_domain(query, destination, entry["reference"], state) if destination else -1

    def runner_domain(self, entry: dict, state: State) -> int:
        """What runtime_tests.py reads for the entry: the catalogue destination and a kind-based query."""
        query = "ScriptedEntryWarningDomain" if entry["kind"] in SCRIPTED_KINDS else "EntryWarningDomain"
        return self.warning_domain(query, entry["destination"], entry["reference"], state)

    # States ------------------------------------------------------------------------------------------
    def base_state(self) -> State:
        return State(locked=dict(self.initial_locks))

    def fixture_state(self, fixture: dict) -> State:
        """ES228_Base plus a window fixture's setstage/startquest steps and the quest and lock facts it verifies."""
        state = self.base_state()
        for step in fixture["steps"]:
            words = step.get("console", "").split()
            if words and words[0].casefold() == "setstage":
                state.set_stage(self.form(words[1]), int(words[2]))
            elif words and words[0].casefold() == "startquest":
                state.running.add(self.form(words[1]))
        for check in fixture.get("verify", []):
            function, value = check.get("function"), check.get("equals")
            if check.get("kind") != "papyrus" or "equals" not in check or check["script"] not in ("Quest", "ObjectReference"):
                continue
            target = self.form(check["self"])
            if function == "GetCurrentStageID":
                state.stage[target] = value
            elif function == "GetStageDone" and value:
                state.done.setdefault(target, set()).add(check["args"][0])
            elif function == "GetStageDone":
                state.done.get(target, set()).discard(check["args"][0])
            elif function == "IsRunning" and value:
                state.running.add(target)
            elif function == "IsRunning":
                state.running.discard(target)
            elif function == "IsLocked":
                state.locked[target] = value
        return state

    def window_text(self, domain: int) -> str:
        text = self.blocked_text[domain]
        if text in ("true", "false"):
            return {"true": "always", "false": "never"}[text]
        parts = []
        for window in self.policy[domain]["windows"]:
            terms = []
            if window["quest"] and window["require_running"]:
                terms.append(f"{self.edid(window['quest'])} running")
            if window["quest"] and window["start_stages"]:
                terms.append(f"{self.edid(window['quest'])} {'/'.join(map(str, window['start_stages']))} done")
            if window["ends"] and not window["residence_release"]:
                terms.append(f"{self.edid(window['end_quest'])} {'/'.join(map(str, window['ends']))} not done")
            if window["door"]:
                state = "starts locked" if self.initial_locks[window["door"]] else "starts unlocked"
                terms.append(f"door {window['door']} locked ({state})")
            parts.append(" and ".join(terms))
        return " or ".join(f"({part})" for part in parts) if len(parts) > 1 else parts[0]


def window_fixtures(paths: list[Path]) -> list[dict]:
    fixtures = {}
    for path in paths:
        if path.is_file():
            for fixture in json.loads(path.read_text(encoding="utf-8")).get("fixtures", []):
                if fixture.get("window"):
                    fixtures[fixture["save"]] = fixture
    return list(fixtures.values())


def classify(model: Model, fixtures: list[dict]) -> list[dict]:
    base = model.base_state()
    states = {fixture["save"]: (fixture["window"], model.fixture_state(fixture)) for fixture in fixtures}
    rows = []
    for entry in model.catalogue["entries"]:
        reference, gate = entry["reference"], model.gate(entry["reference"])
        upper = State(locked=base.locked, every_domain_blocked=True,
                      stage={gate["quest"]: gate["first"]} if gate and gate["quest"] else {})
        destination, query = model.resolve(reference, upper)
        candidates = model.domains_at(destination or entry["destination"])
        row = {"capture": entry["capture"], "reference": reference, "destination": entry["destination"],
               "domain": entry["domain"], "kind": entry["kind"], "initially_disabled": entry["initially_disabled"],
               "resolved_destination": destination, "native_query": query,
               "runner_query": "ScriptedEntryWarningDomain" if entry["kind"] in SCRIPTED_KINDS else "EntryWarningDomain",
               "destination_domains": [model.keys[d] for d in candidates],
               "source_domains": [model.keys[d] for d in model.domains_at(reference)],
               "gate": gate and {**gate, "quest_edid": model.edid(gate["quest"]) if gate["quest"] else None},
               "door_lock": any(leaf[0] == "locked" for d in candidates for leaf in leaves_of(model.blocked[d])),
               "base": {"shader": model.shader_domain(entry, base), "runner": model.runner_domain(entry, base)},
               "upper_bound": model.shader_domain(entry, upper), "windows": {}}
        if entry["initially_disabled"]:
            row["status"] = "initially-disabled"
        elif row["base"]["shader"] >= 0:
            row["status"] = "guarded-from-base"
        elif row["upper_bound"] >= 0:
            row["status"] = "needs-window"
        elif destination:
            row["status"] = "same-domain-source"
        else:
            row["status"] = "no-destination"
        for name, (key, state) in states.items():
            if key == entry["domain"]:
                row["windows"][name] = {"shader": model.shader_domain(entry, state), "runner": model.runner_domain(entry, state)}
        rows.append(row)
    return rows


def summarize(model: Model, rows: list[dict], fixtures: list[dict]) -> list[dict]:
    summary = []
    for index, key in enumerate(model.keys):
        members = [row for row in rows if row["domain"] == key]
        if not members:
            continue
        counts = Counter(row["status"] for row in members)
        summary.append({
            "index": index, "domain": key, "classification": model.policy[index]["classification"],
            "blocked": model.window_text(index), "entries": len(members), **{status: counts[status] for status in STATUSES},
            "door_lock": sum(row["door_lock"] for row in members),
            "gate_stage_windows": sorted({f"{row['gate']['quest_edid']} stage in [{row['gate']['first']}, {row['gate']['end']})"
                                          for row in members if row["gate"] and row["gate"]["quest"]}),
            "runner_disagrees": sum(1 for row in members if row["base"]["runner"] != row["base"]["shader"]
                                    or any(value["runner"] != value["shader"] for value in row["windows"].values())),
            "window_fixtures": {fixture["save"]: window_captures(rows, fixture["save"]) for fixture in fixtures if fixture["window"] == key}})
    return summary


def window_captures(rows: list[dict], save: str) -> list[str]:
    """The captures a window fixture must serve: guarded under it, but not already from ES228_Base."""
    return [row["capture"] for row in rows if row["status"] == "needs-window" and row["windows"].get(save, {}).get("shader", -1) >= 0]


def served(row: dict) -> bool:
    """Whether ES228_Base or one of the domain's window fixtures shows the entry's shader."""
    return row["status"] == "guarded-from-base" or (row["status"] == "needs-window" and any(v["shader"] >= 0 for v in row["windows"].values()))


def fixture_lines(rows: list[dict], fixtures: list[dict]) -> list[str]:
    lines = ["## Window fixtures", "",
             "The entry-shaders row should load a window fixture only for the captures listed here and ES228_Base for every",
             "other capture: in beyond-reach-main, five precursors that stand inside the domain lose their shader once the",
             "domain is blocked. `Declared` compares the fixture's own `captures` list.", "",
             "| Fixture | Window | Captures | Declared |", "|---|---|---|---|"]
    for fixture in fixtures:
        captures = window_captures(rows, fixture["save"])
        declared = "matches" if fixture.get("captures") == captures else f"differs: {fixture.get('captures')}"
        lines.append(f"| {fixture['save']} | {fixture['window']} | {', '.join(captures)} | {declared} |")
    return lines + [""]


def markdown(summary: list[dict], rows: list[dict], fixtures: list[dict]) -> str:
    lines = ["# Entry shader windows", "",
             "Generated by `python tools/recreate/death/entry_windows.py`. Each count is an offline evaluation of the native",
             "shader condition (EntryWarnings.cpp, the controller's warning functions, the generated RealmPolicy) with the",
             "player at the entry, as the entry-shaders row places them. Status, first match wins: initially disabled (the",
             "runner stops); guarded from ES228_Base; needs a window (guarded once the domain's DomainBlocked window and any",
             "gate stage window open); same-domain source (the entry stands inside the destination's domain, so the query",
             "returns -1 in every state); no destination. Door lock counts entries whose guard domain reads a door lock.", "",
             "| # | Domain | DomainBlocked | Entries | Base | Needs window | Disabled | Same domain | No dest | Door lock | Gate stage windows | Runner differs | Window fixture serves |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for item in summary:
        listed = ", ".join(f"{name}: {len(captures)}" for name, captures in item["window_fixtures"].items())
        lines.append(f"| {item['index']} | {item['domain']} | {item['blocked']} | {item['entries']} | {item['guarded-from-base']} | "
                     f"{item['needs-window']} | {item['initially-disabled']} | {item['same-domain-source']} | {item['no-destination']} | "
                     f"{item['door_lock']} | {'; '.join(item['gate_stage_windows'])} | {item['runner_disagrees']} | {listed} |")
    totals = Counter(row["status"] for row in rows)
    lines += ["", "Totals: " + ", ".join(f"{status} {totals[status]}" for status in STATUSES) +
              f"; {len(rows)} entries; {sum(map(served, rows))} guarded in ES228_Base or a window fixture.", ""]
    lines += fixture_lines(rows, fixtures)
    lines += ["## Entries the runner reads differently from the native shader", "",
              "runtime_tests.py queries the catalogue destination with ScriptedEntryWarningDomain for book and precursor",
              "kinds and EntryWarningDomain otherwise. The native shader uses the gate binding's prospective flag and the",
              "gate's quest stage window. These rows disagree in ES228_Base or in their window fixture (native/runner).", "",
              "| Capture | Reference | Kind | Native query | Runner query | ES228_Base | Window fixture |", "|---|---|---|---|---|---|---|"]
    for row in rows:
        windows = {name: value for name, value in row["windows"].items() if value["shader"] != value["runner"]}
        if row["base"]["runner"] != row["base"]["shader"] or windows:
            text = "; ".join(f"{name} {value['shader']}/{value['runner']}" for name, value in windows.items())
            lines.append(f"| {row['capture']} | `{row['reference']}` | {row['kind']} | {row['native_query']} | {row['runner_query']} | "
                         f"{row['base']['shader']}/{row['base']['runner']} | {text} |")
    lines += ["", "## Entries no fixture guards", "", "| Capture | Reference | Domain | Status | Source domains | Destination domains | Gate |",
              "|---|---|---|---|---|---|---|"]
    for row in rows:
        if not served(row):
            gate = row["gate"] and row["gate"]["quest"] and f"{row['gate']['quest_edid']} [{row['gate']['first']}, {row['gate']['end']})"
            lines.append(f"| {row['capture']} | `{row['reference']}` | {row['domain']} | {row['status']} | "
                         f"{', '.join(row['source_domains'])} | {', '.join(row['destination_domains'])} | {gate or ''} |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--policy", type=Path, default=Path(__file__).with_name("realm_policy.json"))
    parser.add_argument("--policy-source", type=Path,
                        default=ROOT / ".scratch/death-perf/generated-source/ElderSouls_Death_RealmPolicy.psc")
    parser.add_argument("--audit", type=Path, default=ROOT / ".scratch/death-audit")
    parser.add_argument("--fixtures", type=Path, action="append",
                        help="fixture definitions holding `window` fixtures (default: fixtures.json and the ShaderWindows fragment)")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    fixtures = window_fixtures(args.fixtures or [Path(__file__).with_name("fixtures.json"), OUT / "ShaderWindows.json"])
    model = Model(args.policy, args.policy_source, args.audit)
    rows = classify(model, fixtures)
    summary = summarize(model, rows, fixtures)
    args.out.mkdir(parents=True, exist_ok=True)
    report = {"domains": summary, "entries": rows, "window_fixtures": [fixture["save"] for fixture in fixtures],
              "initial_locks": model.initial_locks}
    (args.out / "entry-windows.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    text = markdown(summary, rows, fixtures)
    (args.out / "entry-windows.md").write_text(text, encoding="utf-8")
    print(text.split("\n## ")[0])


if __name__ == "__main__":
    main()
