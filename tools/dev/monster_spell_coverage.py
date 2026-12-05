"""Classify monster spells and shouts from pinned plugin bytes, then assign cheap live cast coverage."""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import subprocess
from pathlib import Path
from typing import NamedTuple

import monster_inventory as inventory
from tools.reconstruct.esp_edit import Record
from tools.reconstruct.wjlib import BsaReader

ROOT = inventory.ROOT
VARIANTS = "coverage-variants.json"
EXPORTER = inventory.OUT / "visual-links/bin/MonsterVisualLinks.dll"
WAIT_MARGIN_SECONDS = 5.0
SPELL_TYPES = {0: "spell", 1: "disease", 2: "power", 3: "lesser power", 4: "ability", 5: "poison", 10: "addiction", 11: "voice"}
CAST_TYPES = {0: "constant effect", 1: "fire and forget", 2: "concentration", 3: "scroll"}
TARGET_TYPES = {0: "self", 1: "touch", 2: "aimed", 3: "target actor", 4: "target location"}
CASTABLE_SPELL_TYPES = {0, 2, 3, 11}
CONTAINERS = {"SPEL", "SHOU", "ENCH"}
VISUAL = (set(inventory.VISUAL_TYPES) - CONTAINERS - {"MGEF"}) | {"DUAL"}
READ = {kind.encode() for kind in VISUAL | CONTAINERS | {"MGEF", "NPC_"}}
# MGEF DATA is 152 bytes. These offsets were checked against the record type each pinned link resolves to.
EFFECT_LINKS = {24: "light", 32: "hit shader", 36: "enchant shader", 72: "projectile", 76: "explosion",
                92: "casting art", 96: "hit art", 100: "impact data", 108: "dual cast", 116: "enchant art",
                120: "hit visuals", 124: "enchant visuals", 128: "equip ability"}
DUAL_LINKS = {0: "projectile", 4: "explosion", 8: "effect shader", 12: "hit art", 16: "impact data"}
ASSOCIATED = {"SPEL", "ENCH", "HAZD", "LIGH", "WEAP"}
POLICY = dict(
    custom="A spell or shout is custom when an effect it applies is new or is a vanilla effect whose archetype, typed effect links or scripts differ from the last vanilla master. "
           "New or changed visual records below such an effect, model and texture paths absent from the vanilla Skyrim archives, and scripts on those records are also recorded.",
    vanilla="A new spell FormID that applies only unchanged vanilla effects is vanilla. Unchanged vanilla records stop the traversal, so global replacers of vanilla visuals are not custom.",
    castable="SPEL type spell, power, lesser power or voice with a cast type other than constant effect, or a SHOU with word spells. Abilities, diseases, poisons and constant effects are passive coverage and are never cast-tested.",
    cast_time="SPEL SPIT charge time at byte 12. A SHOU uses the largest charge time of its SNAM word spells.",
    wait=f"Cast time plus {WAIT_MARGIN_SECONDS:g} seconds. Null when the cast time is unresolved.",
)


class Version(NamedTuple):
    raw: bytes
    plugin: dict
    masters: tuple

    @property
    def kind(self):
        return self.raw[:4].decode()

    @property
    def name(self):
        return Path(self.plugin["path"]).name

    def resolve(self, value):
        if not value:
            return None
        slot = value >> 24
        owner = self.masters[slot] if slot < len(self.masters) - 1 else self.masters[-1]
        return f"{owner.casefold()}:{value & 0xffffff:06x}"


def sha256(value: bytes):
    return hashlib.sha256(value).hexdigest()


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())


def relative(path: Path):
    path = Path(path).resolve()
    return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.as_posix()


def frozen_inputs(data, out: Path):
    variants_path = out / VARIANTS
    variants = json.loads(variants_path.read_text(encoding="utf-8"))
    if variants["source_fingerprint"] != data["fingerprint"]:
        raise RuntimeError("Frozen variants do not match the inventory fingerprint")
    pins_path = out / "release-pins.json"
    pins = json.loads(pins_path.read_text(encoding="utf-8"))
    approved = {name.casefold(): value["sha256"] for name, value in pins["plugins"].items()}
    snapshots = variants["input_snapshots"]
    if [row["plugin"].casefold() for row in snapshots] != [Path(row["path"]).name.casefold() for row in data["plugins"]]:
        raise RuntimeError("Frozen input snapshots do not follow the inventory load order")
    for snapshot, plugin in zip(snapshots, data["plugins"]):
        if snapshot["sha256"] not in (plugin["sha256"], approved.get(snapshot["plugin"].casefold())):
            raise RuntimeError("Snapshot is neither the inventory plugin nor an approved release: " + snapshot["plugin"])
    for source in variants["additional_source_pins"]:
        if sha256((ROOT / source["path"]).read_bytes()) != source["sha256"]:
            raise RuntimeError("Approved source snapshot changed: " + source["path"])
    return dict(variants=dict(path=relative(variants_path), sha256=sha256(variants_path.read_bytes()), fingerprint=variants["fingerprint"]),
                release_pins=dict(path=relative(pins_path), sha256=sha256(pins_path.read_bytes()), plugins=pins["plugins"]),
                input_snapshots=snapshots, additional_source_pins=variants["additional_source_pins"],
                accepted_release_changes=variants.get("accepted_release_changes", []))


def record_bodies(path: Path):
    raw = path.read_bytes()
    header = Record(next(inventory.walk(raw))[1])
    masters = tuple(value.rstrip(b"\0").decode("cp1252") for tag, value in header.subs if tag == b"MAST") + (path.name,)
    bodies = {}
    for tag, record, _, _ in inventory.walk(raw):
        version = Version(record, {}, masters)
        bodies[version.resolve(struct.unpack_from("<I", record, 12)[0]) or tag.decode()] = (tag.decode(), Record(record).subs)
    return bodies


def later_approvals(inputs, plugins, paths, visited):
    """Compare each frozen snapshot with a later approved release copy and list the changed records that spell coverage reads."""
    approvals = []
    for snapshot, plugin, frozen in zip(inputs["input_snapshots"], plugins, paths):
        pin = inputs["release_pins"]["plugins"].get(snapshot["plugin"].casefold())
        if not pin or pin["sha256"] == snapshot["sha256"]:
            continue
        row = dict(plugin=snapshot["plugin"], frozen_sha256=snapshot["sha256"], approved_sha256=pin["sha256"],
                   reason=pin.get("reason"), evidence=pin.get("evidence"))
        current = next((path for path in (ROOT / snapshot["path"], ROOT / plugin["path"])
                        if path.is_file() and sha256(path.read_bytes()) == pin["sha256"]), None)
        if current is None:
            raise RuntimeError("No copy of the approved release to compare with the frozen snapshot: " + snapshot["plugin"])
        before, after = record_bodies(frozen), record_bodies(current)
        changed = sorted(key for key in before.keys() | after.keys() if before.get(key) != after.get(key))
        touched = sorted(set(changed) & visited)
        if touched:
            raise RuntimeError(f"Approved release {snapshot['plugin']} changes records that spell coverage reads: {touched}")
        approvals.append(dict(row, compared_path=relative(current),
                              changed_records=[dict(record=key, type=(after.get(key) or before.get(key))[0]) for key in changed],
                              changed_spell_coverage_records=touched))
    return approvals


def pinned_paths(snapshots, plugins, store: Path):
    """Return a hash-verified copy of each frozen snapshot, keeping it in a content-addressed store because lane files change."""
    paths = []
    for snapshot, plugin in zip(snapshots, plugins):
        stored = store / snapshot["sha256"] / snapshot["plugin"]
        attempted = []
        for path in (stored, ROOT / snapshot["path"], ROOT / plugin["path"]):
            actual = sha256(path.read_bytes()) if path.is_file() else None
            attempted.append(dict(path=relative(path), sha256=actual))
            if actual == snapshot["sha256"]:
                if path != stored:
                    keep(path, stored)
                paths.append(stored)
                break
        else:
            raise RuntimeError("No hash-matched copy of a frozen snapshot: " + json.dumps(attempted))
    return paths


def keep(source: Path, stored: Path):
    stored.parent.mkdir(parents=True, exist_ok=True)
    temporary = stored.with_name(stored.name + ".tmp")
    temporary.write_bytes(source.read_bytes())
    temporary.replace(stored)


def seed(paths, out: Path):
    """Store files whose bytes equal a frozen snapshot of the same plugin name."""
    variants = json.loads((out / VARIANTS).read_text(encoding="utf-8"))
    pinned = {(row["plugin"].casefold(), row["sha256"]) for row in variants["input_snapshots"]}
    for path in paths:
        actual = sha256(path.read_bytes())
        if (path.name.casefold(), actual) not in pinned:
            raise RuntimeError(f"{path} is not a frozen snapshot: {actual}")
        keep(path, out / "spell-coverage/pinned" / actual / path.name)


def read_records(snapshots, plugins, paths):
    winners, vanilla = {}, {}
    for snapshot, plugin, path in zip(snapshots, plugins, paths):
        raw = path.read_bytes()
        if sha256(raw) != snapshot["sha256"]:
            raise RuntimeError("Pinned snapshot changed: " + relative(path))
        header = Record(next(inventory.walk(raw))[1])
        masters = tuple(value.rstrip(b"\0").decode("cp1252") for tag, value in header.subs if tag == b"MAST") + (snapshot["plugin"],)
        plugin = dict(plugin, path=snapshot["path"])
        for tag, record, _, _ in inventory.walk(raw):
            if tag in READ:
                version = Version(record, plugin, masters)
                key = version.resolve(struct.unpack_from("<I", record, 12)[0])
                winners[key] = version
                if snapshot["plugin"].casefold() in inventory.VANILLA:
                    vanilla[key] = version
    return winners, vanilla


def typed_links(snapshots, paths, winners, folder: Path):
    """Run the inventory's pinned Mutagen exporter over the pinned snapshot bytes."""
    folder.mkdir(parents=True, exist_ok=True)
    plan = dict(paths=[str(path.resolve()) for path in paths],
                targets=sorted(f"{key.split(':')[1]}:{key.split(':')[0]}" for key, version in winners.items() if version.kind in VISUAL))
    stamp = dict(plan_sha256=digest(plan), snapshots=[row["sha256"] for row in snapshots], exporter_sha256=sha256(EXPORTER.read_bytes()),
                 exporter_source_sha256=sha256((ROOT / "tools/dev/MonsterVisualLinks/Program.cs").read_bytes()))
    links_path, stamp_path = folder / "typed-links.jsonl", folder / "typed-links.json"
    recorded = json.loads(stamp_path.read_text(encoding="utf-8")) if stamp_path.is_file() else {}
    if {key: recorded.get(key) for key in stamp} != stamp or not links_path.is_file() or sha256(links_path.read_bytes()) != recorded.get("links_sha256"):
        plan_path, temporary = folder / "typed-links-plan.json", folder / "typed-links.jsonl.tmp"
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        result = subprocess.run(["dotnet", str(EXPORTER), str(plan_path), str(temporary)], capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError("Typed link export failed: " + (result.stdout + result.stderr)[-2000:])
        temporary.replace(links_path)
        recorded = dict(stamp, links_sha256=sha256(links_path.read_bytes()))
        inventory.save(stamp_path, recorded)
    by_path = {str(path.resolve()).casefold(): row["plugin"].casefold() for row, path in zip(snapshots, paths)}
    links = {}
    with links_path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            row = json.loads(line)
            key = canonical(row["key"])
            links[(by_path[row["path"].casefold()], key)] = sorted({(canonical(link["key"]), link["expected"]) for link in row["links"]})
    return links, dict(recorded, path=relative(links_path), records=len(links))


def canonical(form_key):
    local, owner = form_key.split(":", 1)
    return owner.casefold() + ":" + local.casefold()


def vanilla_archives(snapshots):
    master = next(row for row in snapshots if row["plugin"].casefold() == "skyrim.esm")
    members, archives = set(), []
    for path in sorted((ROOT / master["path"]).parent.glob("Skyrim - *.bsa")):
        reader = BsaReader(path)
        try:
            names = sorted(name.replace("\\", "/").casefold() for name in reader.files)
        finally:
            reader.close()
        members.update(names)
        archives.append(dict(path=relative(path), bytes=path.stat().st_size, members=len(names), member_list_sha256=digest(names)))
    if not archives:
        raise RuntimeError("No vanilla Skyrim archives beside the pinned Skyrim.esm")
    return members, archives


class Pinned:
    """Winning and last-vanilla record versions with their typed links, read from the pinned snapshots."""

    def __init__(self, winners, vanilla, typed, vanilla_assets, asset_checks, drift):
        self.winners, self.vanilla, self.typed = winners, vanilla, typed
        self.vanilla_assets, self.asset_checks, self.drift = vanilla_assets, asset_checks, drift
        self.rows, self.statuses, self.visited = {}, {}, set()

    def kind(self, key):
        version = self.winners.get(key)
        return version.kind if version else None

    def row(self, key, version):
        cache = (key, version.name)
        if cache not in self.rows:
            self.rows[cache] = inventory.decode_record(version.raw, version.plugin, list(version.masters))
        return self.rows[cache]

    def links(self, key, version):
        """Return (role, target) pairs and, for effects, the associated item that the projection also compares."""
        record = Record(version.raw)
        if version.kind in ("SPEL", "ENCH"):
            return [("effect", version.resolve(struct.unpack_from("<I", value)[0])) for tag, value in record.subs if tag == b"EFID" and len(value) == 4]
        if version.kind == "SHOU":
            return [(f"word {index + 1} spell", spell) for index, (_, spell, _) in enumerate(self.words(version))]
        if version.kind in ("MGEF", "DUAL"):
            data = record.get(b"DATA") or b""
            fields = EFFECT_LINKS if version.kind == "MGEF" else DUAL_LINKS
            links = [(role, version.resolve(struct.unpack_from("<I", data, offset)[0])) for offset, role in fields.items() if len(data) >= offset + 4]
            if version.kind == "MGEF" and len(data) >= 12:
                links.append(("associated item", version.resolve(struct.unpack_from("<I", data, 8)[0])))
            return links
        return [("typed " + expected, target) for target, expected in self.typed.get((version.name.casefold(), key), [])
                if self.kind(target) in VISUAL | CONTAINERS | {"MGEF"}]

    def words(self, version):
        return [(version.resolve(struct.unpack_from("<I", value)[0]), version.resolve(struct.unpack_from("<I", value, 4)[0]), struct.unpack_from("<f", value, 8)[0])
                for tag, value in Record(version.raw).subs if tag == b"SNAM" and len(value) == 12]

    def children(self, key, version):
        return [(role, target) for role, target in self.links(key, version)
                if target and (role != "associated item" or self.kind(target) in ASSOCIATED)]

    def projection(self, key, version):
        row = self.row(key, version)
        scripts = sorted((dict(script, properties=sorted(script["properties"], key=lambda item: item["name"])) for script in row["scripts"]),
                         key=lambda script: script["name"].casefold())
        value = dict(links=sorted((role, target) for role, target in self.links(key, version) if target), scripts=scripts)
        if version.kind == "MGEF":
            data = Record(version.raw).get(b"DATA") or b""
            value["archetype"] = struct.unpack_from("<I", data, 64)[0] if len(data) >= 68 else None
        else:
            value["assets"] = sorted((asset["field"], asset["path"]) for asset in row["assets"])
        return value

    def status(self, key):
        """Return new, changed or vanilla, with the projection fields that differ for a changed vanilla record."""
        if key not in self.statuses:
            winner = self.winners[key]
            base = self.vanilla.get(key)
            if key.split(":", 1)[0] not in inventory.VANILLA:
                self.statuses[key] = ("new", [])
            elif base is None:
                self.statuses[key] = ("new", ["vanilla-namespace FormID absent from the vanilla masters"])
            elif winner.name.casefold() in inventory.VANILLA:
                self.statuses[key] = ("vanilla", [])
            else:
                before, after = self.projection(key, base), self.projection(key, winner)
                changed = sorted(field for field in after if before.get(field) != after[field])
                self.statuses[key] = ("changed", changed) if changed else ("vanilla", [])
        return self.statuses[key]

    def evidence(self, root):
        reasons, effects, review, missing, seen = [], [], [], [], set()
        stack = [(root, ())]
        while stack:
            key, via = stack.pop()
            if key in seen:
                continue
            seen.add(key)
            version = self.winners.get(key)
            if version is None:
                missing.append(key)
                review.append(f"Unresolved record {key} via {' > '.join(via)}")
                continue
            path = (*via, key)
            children = sorted(self.children(key, version), reverse=True)
            if version.kind in CONTAINERS:
                stack += [(target, path) for _, target in children]
                continue
            status, fields = self.status(key)
            if version.kind == "MGEF":
                effects.append(dict(effect=key, edid=self.row(key, version)["edid"], status=status))
            if key in self.drift:
                review.append(f"Pinned typed links for {key} differ from the inventory's visual dependencies")
            if status == "vanilla":
                continue
            row = self.row(key, version)
            reasons.append(dict(kind=f"{status} {'effect' if version.kind == 'MGEF' else 'visual record'}", record=key, type=version.kind,
                                edid=row["edid"], plugin=version.name, via=list(via), **(dict(changed=fields) if fields else {})))
            for asset in row["assets"]:
                if asset["path"] not in self.vanilla_assets:
                    check = self.asset_checks.get(asset["path"])
                    reasons.append(dict(kind="custom asset", record=key, field=asset["field"], path=asset["path"],
                                        exists=check["exists"] if check else None, provider=(check or {}).get("provider")))
                    if not check or not check["exists"]:
                        review.append(f"Asset {asset['path']} on {key} is {'missing' if check else 'absent from the inventory asset checks'}")
            reasons += [dict(kind="script", record=key, script=script["name"]) for script in row["scripts"]]
            stack += [(target, path) for _, target in children]
        self.visited |= seen
        return reasons, effects, review, missing

    def spit(self, version):
        data = Record(version.raw).get(b"SPIT")
        if not data or len(data) != 36:
            return None
        cost, flags, spell_type, charge, cast_type, target, duration, reach, perk = struct.unpack("<IIIfIIffI", data)
        return dict(cost=cost, flags=f"0x{flags:08x}", spell_type=spell_type, spell_type_name=SPELL_TYPES.get(spell_type),
                    charge_time_seconds=round(charge, 6), cast_type=cast_type, cast_type_name=CAST_TYPES.get(cast_type),
                    target_type=target, target_type_name=TARGET_TYPES.get(target), cast_duration_seconds=round(duration, 6),
                    range=round(reach, 6), half_cost_perk=version.resolve(perk))

    def describe(self, key):
        version = self.winners.get(key)
        if version is None:
            return dict(kind=None, custom=False, castable=False, passive=False, unresolved=True, cast_time_seconds=None, wait_seconds=None,
                        reasons=[], effects=[], review=["Spell record is absent from the pinned plugins"])
        row = self.row(key, version)
        reasons, effects, review, missing = self.evidence(key)
        unresolved = bool(missing)
        value = dict(kind=version.kind, edid=row["edid"], name=row["name"], plugin=version.name)
        cast_time, castable = None, False
        if version.kind == "SPEL":
            spit = self.spit(version)
            value["spit"] = spit
            if spit is None:
                unresolved = True
                review.append("SPIT is missing or is not 36 bytes; castability and cast time are unresolved")
            else:
                castable = spit["spell_type"] in CASTABLE_SPELL_TYPES and spit["cast_type"] != 0
                if spit["spell_type"] in CASTABLE_SPELL_TYPES and spit["cast_type"] == 0:
                    review.append("Castable spell type with a constant-effect cast type is recorded as passive")
                if castable:
                    cast_time = spit["charge_time_seconds"]
        elif version.kind == "SHOU":
            words = []
            for word, spell, recovery in self.words(version):
                child = self.winners.get(spell)
                words.append(dict(word=word, spell=spell, recovery_seconds=round(recovery, 6),
                                  spit=self.spit(child) if child and child.kind == "SPEL" else None))
            value["words"] = words
            spells = [word for word in words if word["spell"]]
            castable = bool(spells)
            if not spells:
                review.append("Shout has no word spells, so nothing is cast")
            elif all(word["spit"] for word in spells):
                cast_time = max(word["spit"]["charge_time_seconds"] for word in spells)
            else:
                unresolved = True
                review.append("A word spell lacks a 36-byte SPIT; cast time is unresolved")
        else:
            unresolved = True
            review.append(f"{version.kind} is neither a spell nor a shout")
        if cast_time is not None and not cast_time >= 0:
            unresolved = True
            review.append(f"Cast time {cast_time} is not a non-negative real value")
            cast_time = None
        custom = bool(reasons)
        if not custom:
            reasons = [dict(kind="vanilla only", effects=[effect["effect"] for effect in effects])]
        return dict(value, custom=custom, castable=castable, passive=not castable and version.kind == "SPEL" and value["spit"] is not None,
                    unresolved=unresolved, cast_time_seconds=cast_time, wait_seconds=None if cast_time is None else cast_time + WAIT_MARGIN_SECONDS,
                    wait_margin_seconds=WAIT_MARGIN_SECONDS, reasons=reasons, effects=effects, review=review)


def analyze(data, out: Path):
    """Return (metadata keyed by spell or shout ID, input provenance)."""
    out = Path(out)
    inputs = frozen_inputs(data, out)
    store = out / "spell-coverage/pinned"
    paths = pinned_paths(inputs["input_snapshots"], data["plugins"], store)
    winners, vanilla = read_records(inputs["input_snapshots"], data["plugins"], paths)
    typed, export = typed_links(inputs["input_snapshots"], paths, winners, out / "spell-coverage")
    members, archives = vanilla_archives(inputs["input_snapshots"])
    compared, drift = 0, set()
    for key, dependencies in data["visual_dependencies"].items():
        version = winners.get(key)
        if version is None or version.kind not in VISUAL or (version.name.casefold(), key) not in typed:
            continue
        compared += 1
        pinned = {target for target, _ in typed[(version.name.casefold(), key)] if target in winners and winners[target].kind in inventory.VISUAL_TYPES}
        if pinned != set(dependencies):
            drift.add(key)
    pinned = Pinned(winners, vanilla, typed, members, data.get("asset_checks", {}), drift)
    spells = sorted({spell["id"] for monster in data["monsters"] for spell in monster["spells"]})
    metadata = {key: pinned.describe(key) for key in spells}
    provenance = dict(inventory_fingerprint=data["fingerprint"], **inputs, pinned_store=relative(store), typed_links=export, vanilla_archives=archives,
                      later_release_approvals=later_approvals(inputs, data["plugins"], paths, pinned.visited),
                      typed_link_crosscheck=dict(compared=compared, agreed=compared - len(drift), drift=sorted(drift)))
    return metadata, provenance


def analyze_spells(data, out):
    return analyze(data, out)[0]


def summarize(metadata):
    values = list(metadata.values())
    return dict(total=len(values), custom=sum(v["custom"] for v in values), vanilla=sum(not v["custom"] for v in values),
                castable=sum(v["castable"] for v in values), passive=sum(v["passive"] for v in values),
                custom_castable=sum(v["custom"] and v["castable"] for v in values), custom_passive=sum(v["custom"] and v["passive"] for v in values),
                custom_only_changed_vanilla_records=sum(v["custom"] and not any(r["kind"].startswith("new ") for r in v["reasons"]) for v in values),
                unresolved=sum(v["unresolved"] for v in values), with_review=sum(bool(v["review"]) for v in values),
                unresolved_cast_time=sum(v["castable"] and v["cast_time_seconds"] is None for v in values),
                shouts=sum(v["kind"] == "SHOU" for v in values))


def assign_coverage(data, metadata, tier1_cases):
    """Assign each custom castable spell once to a tier-1 representative, then cover the rest with the fewest in-scope casters."""
    spells = {monster["id"]: sorted({spell["id"] for spell in monster["spells"]}) for monster in data["monsters"]}
    failures = {monster["id"]: bool(monster.get("static_failures")) for monster in data["monsters"]}
    target = lambda key: metadata[key]["custom"] and metadata[key]["castable"]
    tier1, assigned, covered_passive = {}, set(), {}
    for case in tier1_cases:
        representative = case["representative"]
        picks = [key for key in spells[representative] if target(key) and key not in assigned]
        assigned.update(picks)
        tier1.setdefault(representative, []).extend(picks)
        passive = [key for key in spells[representative] if metadata[key]["custom"] and metadata[key]["passive"]]
        if passive:
            covered_passive[representative] = passive
    on_representatives = {key for case in tier1_cases for key in spells[case["representative"]]}
    scope = list(dict.fromkeys(base for case in tier1_cases for base in case["members"]))
    in_scope = {key for base in scope for key in spells[base]}
    remaining = {key for key in in_scope if target(key) and key not in on_representatives}
    tier2, casters = [], []
    while remaining:
        caster = min(scope, key=lambda base: (-len(remaining.intersection(spells[base])), failures[base], base))
        casters.append(caster)
        for key in sorted(remaining.intersection(spells[caster])):
            tier2.append(dict(spell=key, caster=caster, cast_time_seconds=metadata[key]["cast_time_seconds"], wait_seconds=metadata[key]["wait_seconds"]))
        remaining.difference_update(spells[caster])
    passive_seen = {key for keys in covered_passive.values() for key in keys}
    uncovered_passive = sorted(key for key in in_scope if metadata[key]["custom"] and metadata[key]["passive"] and key not in passive_seen)
    cast_targets = [key for keys in tier1.values() for key in keys] + [item["spell"] for item in tier2]
    review = [dict(spell=key, reason="Cast target has no resolved cast time; wait is null") for key in cast_targets if metadata[key]["wait_seconds"] is None]
    review += [dict(spell=key, reason=reason) for key in sorted(in_scope) for reason in metadata[key]["review"]]
    review += [dict(spell=key, reason="Custom passive spell is on no tier-1 representative; it is not cast-tested") for key in uncovered_passive]
    out_of_scope = sorted({key for keys in spells.values() for key in keys if target(key)} - in_scope)
    waits = [metadata[key]["wait_seconds"] for key in cast_targets if metadata[key]["wait_seconds"] is not None]
    counts = dict(tier1_representatives=len(tier1), tier1_cast_targets=len(assigned), tier2_cast_targets=len(tier2), tier2_casters=len(casters),
                  in_scope_custom_castable=sum(target(key) for key in in_scope), in_scope_vanilla_skipped=sum(not metadata[key]["custom"] for key in in_scope),
                  custom_passive_covered=len(passive_seen), custom_passive_uncovered=len(uncovered_passive),
                  out_of_scope_custom_castable=len(out_of_scope), unresolved_wait=len(cast_targets) - len(waits), resolved_wait_seconds=round(sum(waits), 6))
    return dict(tier1_targets=tier1, tier2_targets=tier2, passive_coverage=dict(covered=covered_passive, uncovered=uncovered_passive),
                out_of_scope_custom_castable=out_of_scope, counts=counts, review=review)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=inventory.OUT)
    parser.add_argument("--seed", type=Path, action="append", default=[],
                        help="Store a file whose bytes equal a frozen snapshot when its lane and MO2 copies have changed")
    args = parser.parse_args()
    out = args.out.resolve()
    seed(args.seed, out)
    data = json.loads((out / "inventory.json").read_text(encoding="utf-8"))
    metadata, provenance = analyze(data, out)
    result = dict(schema=1, policy=POLICY, inputs=provenance, counts=summarize(metadata), spells=metadata)
    inventory.save(out / "spell-coverage/metadata.json", result)
    print(json.dumps(dict(counts=result["counts"], typed_link_crosscheck={key: value for key, value in provenance["typed_link_crosscheck"].items() if key != "drift"},
                          metadata=relative(out / "spell-coverage/metadata.json"))), flush=True)


if __name__ == "__main__":
    main()
