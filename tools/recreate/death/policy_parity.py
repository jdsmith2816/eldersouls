"""Compare the generated Papyrus realm policy with the native queries on fixture saves.

The row calls both sides for every domain and recovery owner, and GetStageDone plus IsRunning
for every pack quest. A non-zero mismatch count fails. A save that does not load is not a match.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PACKS = ROOT / "plugins/elder-souls-death/packs"
FIXTURES = Path(__file__).with_name("fixtures.json")
QUEST = {"form": "ElderSouls_Death_MainQuest"}
PLAYER = {"form": "0x14"}


def pack_rows() -> tuple[list[dict], list[dict], dict[str, set[int]]]:
    domains = []
    owners = []
    stages: dict[str, set[int]] = {}
    for path in sorted(PACKS.glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        for domain in document.get("domains", []):
            domains.append(domain)
            for window in domain.get("windows", []):
                for quest, values in ((window.get("quest"), window.get("start_stages", [])),
                                      (window.get("end_quest"), window.get("ends", []))):
                    if quest:
                        stages.setdefault(quest, set()).update(int(value) for value in values)
        for owner in document.get("recovery_owners", []):
            owners.append(owner)
            stages.setdefault(owner["quest"], set())
    return domains, owners, stages


def fixture_saves() -> list[str]:
    body = json.loads(FIXTURES.read_text(encoding="utf-8"))
    rows = body["fixtures"] if isinstance(body, dict) else body
    names = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        save = row.get("save")
        if isinstance(save, str) and save not in names:
            names.append(save)
    return names


def compare(row, who: str | None = None) -> dict:
    """Call both implementations. `row` is a DevBench Row already in a loaded save."""
    if who:
        import sys
        sys.path.insert(0, str(ROOT / "tools/dev"))
        sys.path.insert(0, str(ROOT / "tools/reconstruct"))
        from lane import require_claim
        from paths import MO2
        require_claim(MO2, who)
    domains, owners, stages = pack_rows()
    mismatches = []
    missing = []
    calls = 0

    def both(name, old, new):
        nonlocal calls
        calls += 1
        if old != new:
            mismatches.append({"name": name, "old": old, "new": new})

    count = row.papyrus("ESDeathNative", "PolicyDomainCount", [])
    if count != len(domains):
        mismatches.append({"name": "domain count", "old": len(domains), "new": count})
    for domain in domains:
        slot = domain["index"]
        both(f"{domain['key']} blocked",
             row.papyrus("ElderSouls_Death_RealmPolicy", "DomainBlocked", [slot], QUEST),
             row.papyrus("ESDeathNative", "PolicyDomainBlocked", [slot]))
        both(f"{domain['key']} released",
             row.papyrus("ElderSouls_Death_RealmPolicy", "ReleasedDomain", [slot], QUEST),
             row.papyrus("ESDeathNative", "PolicyReleased", [slot]))
        both(f"{domain['key']} quest recovery",
             row.papyrus("ElderSouls_Death_RealmPolicy", "QuestRecoveryDomain", [slot], QUEST),
             row.papyrus("ESDeathNative", "PolicyQuestRecovery", [slot]))
    for owner in owners:
        try:
            quest = row.resolve(owner["quest"])
        except ValueError:
            missing.append(owner["quest"])
            continue
        both(f"{owner['key']} alias",
             row.papyrus("ElderSouls_Death_RealmPolicy", "AliasOwnsRecovery", [quest, owner["alias"], PLAYER], QUEST),
             row.papyrus("ESDeathNative", "PolicyAliasOwns", [quest, owner["alias"]]))
    for quest_id, values in sorted(stages.items()):
        try:
            quest = row.resolve(quest_id)
        except ValueError:
            missing.append(quest_id)
            continue
        both(f"{quest_id} running",
             row.papyrus("Quest", "IsRunning", [], quest),
             row.papyrus("ESDeathNative", "PolicyQuestRunning", [quest]))
        for stage in sorted(stage for stage in values if stage > 0):
            both(f"{quest_id} stage {stage}",
                 row.papyrus("Quest", "GetStageDone", [stage], quest),
                 row.papyrus("ESDeathNative", "PolicyStageDone", [quest, stage]))
    return {"calls": calls, "mismatches": mismatches, "missing": missing, "domains": len(domains),
            "owners": len(owners), "quests": len(stages)}
