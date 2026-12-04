"""Generate console test rows from the selected profile without opening the game."""
from __future__ import annotations

from collections import defaultdict, deque
import json
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
sys.path.insert(0, str(ROOT / "tools/fix"))
from esp_edit import Plugin
from paths import MO2
from groupb import providers

UNRESOLVED = ROOT / ".scratch/monsters-fix/missing/unresolved-tests.json"
TEXT_TAGS = {b"EDID", b"FULL", b"DESC", b"MODL", b"MOD2", b"MOD3", b"MOD4", b"MOD5", b"ANAM", b"ICON", b"MICO",
             b"DMDL", b"TX00", b"TX01", b"TX02", b"TX03", b"TX04", b"TX05", b"TX06", b"TX07", b"NAM1", b"VMAD"}


def creature_users(merge: Path) -> tuple[dict, dict]:
    """Reverse FormID links inside the merge: aligned uint32 values that name a record in it."""
    plugin = Plugin(merge)
    owners = plugin.masters + [merge.name]
    records = {f"{owners[r.fid >> 24]}:{r.fid & 0xFFFFFF:06X}".casefold(): r for r in plugin.records()}
    by_fid = {r.fid: key for key, r in records.items()}
    users = defaultdict(set)
    for key, record in records.items():
        for tag, data in record.subs:
            if tag in TEXT_TAGS or len(data) % 4:
                continue
            for value in struct.unpack(f"<{len(data) // 4}I", data):
                target = by_fid.get(value)
                if target and target != key:
                    users[target].add(key)
    return records, users


def spawners(start: str, records: dict, users: dict, limit: int = 2) -> list[str]:
    """Nearest NPC_ bases that reach a record through at most five reverse links."""
    found, seen, queue = [], {start}, deque([(start, 0)])
    while queue:
        key, depth = queue.popleft()
        if records.get(key) is not None and records[key].type == "NPC_":
            found.append(key)
            continue
        if depth == 5:
            continue
        for user in sorted(users.get(key, ())):
            if user not in seen:
                seen.add(user)
                queue.append((user, depth + 1))
    named = sorted(found, key=lambda key: (records[key].text(b"FULL") is None, key))
    return named[:limit]


def main() -> None:
    prefixes = {}
    full, light = 0, 0
    for path in providers(MO2):
        with path.open("rb") as stream:
            flags = struct.unpack_from("<I", stream.read(24), 8)[0]
        if flags & 0x200:
            prefixes[path.name.casefold()] = (0xFE000000 | light << 12, True)
            light += 1
        else:
            prefixes[path.name.casefold()] = (full << 24, False)
            full += 1

    def form(identity: str) -> str:
        owner, local = identity.rsplit(":", 1)
        prefix, small = prefixes[owner.casefold()]
        ident = int(local, 16)
        if small and ident >= 0x1000:
            raise ValueError(f"Invalid light-plugin local ID: {identity}")
        return f"{prefix | ident:08X}"

    def mm(local: str) -> str:
        return form("Monsters Merged.esp:" + local)

    rows = []

    def row(name: str, commands: list[str], steps: str, expected: str) -> None:
        rows.append({"test": name, "commands": commands, "steps": steps, "expected": expected, "executed": False})

    spawn_necro = "player.placeatme " + mm("001F97") + " 1"
    row("Necromancer placement and expiry", [spawn_necro],
        "Fight the Necro Priest away from the player. Observe its summon cast; the first howl spell has three effects with 20-second durations.",
        "Three skeletons appear beside their caster, not beside the player. Each effect retains its configured base and count. They disappear when the 20-second effects end.")
    row("Necromancer death", [spawn_necro, "kill"],
        "After a summon cast, select the caster in the console and run kill before expiry.",
        "All owned summons disappear by the next 0.25-second status check. No HowlSummonWolfFXSScript None-call occurs.")
    row("Necromancer unload", [spawn_necro],
        "After a summon cast, leave the caster's loaded area before expiry. Return after the effect would expire.",
        "The effect dismisses its summons on caster unload. No extra skeletons remain on return.")
    row("Necrophage death", ["player.placeatme " + mm("0020D4") + " 1", "kill"],
        "Select the spawned Rotfiend and run kill. Inspect the death site and Papyrus log.",
        "The configured explosion and ingredient drop appear once. The actor is removed without parent-wisp None-call errors.")
    row("Czart hypnosis", ["player.placeatme " + mm("00163E") + " 1"],
        "Fight the Czart until it casts hypnosis. Let the effect finish. Repeat while killing the caster during the effect.",
        "The existing hypnosis particles visibly start for the actual Czart self shout and clear when its effect ends. The shared particle script and spell duration are unchanged.")
    row("Seeker delayed transition and polling", ["prid " + form("Dragonborn.esm:03BC84"), "enable", "moveto player"],
        "Use a disposable save. Fight this actual scripted reference, not a fresh copy of its base. Hit it during its one-second setup, fight it from beyond 512 units, then approach or leave its cell.",
        "It returns to visible normal speed after interruption or proximity. It does not become invisible again from a stale continuation. Polling stops on normal state, detach or death; no busy loop remains.")
    row("Jyrik forms", ["player.placeatme " + mm("017164") + " 1"],
        "Observe fire, frost and storm selections in a test fight. Inspect the three ability spells after each transition, especially fire to storm.",
        "Only the selected elemental ability remains. Storm removes both fire and frost.")
    row("Bogmort sacrifice cancellation", [],
        "Use the existing sacrifice quest in a disposable save. Clear its sacrifice alias before the eight-game-hour callback. Also replace the alias during its existing five-second item-transfer wait.",
        "An empty alias cancels cleanly. The old callback handles only its captured reference and does not clear or transfer items from a newly assigned sacrifice.")
    merge = next(path for path in providers(MO2) if path.name.casefold() == "monsters merged.esp")
    records, users = creature_users(merge)
    asset_rows = []
    for group, assets in json.loads(UNRESOLVED.read_text(encoding="utf-8"))["groups"].items():
        for asset in assets:
            commands, creatures = [], {}
            for test in asset["tests"]:
                record = test["record"]
                ident = form(record["id"])
                if record["type"] == "SPEL" and test["commands"][0].startswith("player.cast"):
                    lines = ["player.addspell " + ident]
                else:
                    lines = [command.replace("<BASE_RUNTIME_ID>", ident).replace("<ITEM_RUNTIME_ID>", ident)
                             .replace("<SPELL_RUNTIME_ID>", ident).replace("<SNDR_RUNTIME_ID>", ident)
                             for command in test["commands"]]
                commands += [line for line in lines if line not in commands]
                for npc in spawners(record["id"].casefold(), records, users):
                    creatures[npc] = records[npc].text(b"FULL") or records[npc].text(b"EDID")
            chosen = list(creatures)[:3]
            asset_rows.append({"creature": group, "asset": asset["asset"], "classification": asset["source_classification"],
                               "disposition": asset["disposition"], "expected": asset["expected_failure"],
                               "spawn": [f"player.placeatme {form(npc)} 1" for npc in chosen],
                               "spawn_names": [creatures[npc] for npc in chosen], "direct": commands, "executed": False})
    for name, actor, analog in [("Covetous Demon", "0015A8", "mammoth; quieter than the giant reference"),
                                 ("Ancient Nordic Sentinel", "00103C", "giant"), ("Cyclops", "0015DE", "giant")]:
        row(name + " footsteps", ["player.placeatme " + mm(actor) + " 1"],
            "Record nearby walking at the same distance, sliders and output settings as the vanilla comparison. Compare one creature at a time.",
            "Footsteps are no louder than the giant reference. The file-level target uses " + analog + ". Source distortion is unchanged.")
    row("Zombie Dog voice", ["player.placeatme " + mm("002E95") + " 1"],
        "Compare its voice to a vanilla dog at the same distance and settings.",
        "The voice is no louder than the vanilla dog. Both descriptors sharing the sample use the approved attenuation.")
    out = ROOT / ".scratch/monsters-fix"
    out.mkdir(parents=True, exist_ok=True)
    report = {"instance": str(MO2.relative_to(ROOT)), "plugin_prefixes": prefixes, "tests": rows,
              "unresolved_assets": asset_rows,
              "unresolved_asset_method": "Spawn bases are the nearest NPC_ records reaching the affected record through aligned FormID values inside Monsters Merged.esp. Direct commands use the affected record itself."}
    (out / "in-game-tests.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    text = ["# Monsters in-game tests", "", "Use a disposable save. Reload after each destructive test. No row has been executed.",
            "", "These console IDs come from the selected profile. Resolve canonical IDs again if the load order changes.", ""]
    for item in rows:
        text += ["## " + item["test"], "", "Commands: " + ("; ".join("`" + c + "`" for c in item["commands"]) or "Use the existing quest transaction."), "", item["steps"], "", "Pass: " + item["expected"], ""]
    text += ["## Uncorrected asset paths", "",
             f"{sum(row['classification'] == 'unrecoverable' for row in asset_rows)} unrecoverable paths and "
             f"{sum(row['classification'] != 'unrecoverable' for row in asset_rows)} unapproved path mismatch stay unchanged. "
             "Spawn the creature, let it fight, cast and die, then run the direct commands. For an added spell, equip it and cast it at the ground and at a spawned creature. "
             "Expected symptoms are inferences until observed. Evidence is in [unresolved-tests.md](missing/unresolved-tests.md).", ""]
    for group in dict.fromkeys(row["creature"] for row in asset_rows):
        text += ["### " + group, ""]
        for row in (r for r in asset_rows if r["creature"] == group):
            spawn = "; ".join(f"`{c}` ({n})" for c, n in zip(row["spawn"], row["spawn_names"])) or "No creature reaches it."
            direct = "; ".join(f"`{c}`" for c in row["direct"]) or "None. No active record reaches this path, so no console step can exercise it."
            text += [f"- `{row['asset']}` ({row['classification']}). Spawn: {spawn} Direct: {direct} Expected: {row['expected']}"]
        text.append("")
    (out / "in-game-tests.md").write_text("\n".join(text), encoding="utf-8")
    print(f"Wrote {len(rows)} core rows and {len(asset_rows)} unresolved-asset rows; none executed; no instance files changed")


if __name__ == "__main__":
    main()
