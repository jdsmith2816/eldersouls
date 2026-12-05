import pytest

import start_claims
from start_claims import (CLAIM, DECIDED, DUNGEON, IMPRISONED, JAIL, JAIL_KEYWORD, MQ101, STARTS, WARN_CELL, WARN_HELGEN,
                          WARN_HERE, claim_outcome, disagreements, statue_warnings)

DUNGEON_KW, HOUSE_KW, OTHER_KW = "Skyrim.esm:0130DB", "Skyrim.esm:0FC1A3", "Skyrim.esm:0130E0"
RECORDS = {
    "Cave": {"KWDA": [DUNGEON_KW]},
    "HomeInCave": {"KWDA": [DUNGEON_KW, HOUSE_KW]},
    "Hold": {"KWDA": [DUNGEON_KW]},
    "ChildOfHold": {"KWDA": [OTHER_KW], "PNAM": "Hold"},
    "Prison": {"KWDA": [JAIL_KEYWORD, DUNGEON_KW]},
}


def outcome(cell, location, unsafe=()):
    return claim_outcome(cell, location, RECORDS, {DUNGEON_KW}, {HOUSE_KW}, set(unsafe))


def test_dungeon_location_defers_the_claim_unless_it_is_a_player_house():
    assert outcome("CaveCell", "Cave") == DUNGEON
    assert outcome("HomeCell", "HomeInCave") == CLAIM


def test_only_the_location_own_keywords_count_as_papyrus_haskeyword_does():
    assert outcome("TownCell", "ChildOfHold") == CLAIM
    assert outcome("WildCell", None) == CLAIM


def test_jail_places_defer_as_jail_before_the_dungeon_test():
    assert outcome("PrisonCell", "Prison") == JAIL
    assert outcome("GuardedCell", "Cave", unsafe=["GuardedCell"]) == JAIL


def test_curator_decisions_report_every_start_that_gets_another_outcome():
    rows = [{"label": label, "outcomes": [expected]} for label, expected in DECIDED.items()]
    assert disagreements(rows) == []
    rows = [{"label": label, "outcomes": [CLAIM if label == "Forsworn native" else DUNGEON if label == "Thalmor Embassy agent" else expected]}
            for label, expected in DECIDED.items()]
    assert disagreements(rows) == [f"Forsworn native: expected {DUNGEON}, got {CLAIM}",
                                   f"Thalmor Embassy agent: expected {CLAIM}, got {DUNGEON}"]
    rows = [{"label": label, "outcomes": [expected, CLAIM] if label == "Witch in a lair" else [expected]} for label, expected in DECIDED.items()]
    assert disagreements(rows) == [f"Witch in a lair: expected {DUNGEON}, got {DUNGEON}, {CLAIM}"]


def row(label, outcomes, infos=("Plugin.esp:000001",)):
    return {"label": label, "outcomes": outcomes, "infos": list(infos)}


def test_every_info_of_a_deferred_start_gets_its_warning_and_claiming_starts_get_none():
    rows = [row("Jail", [JAIL], ["NB.esp:000001", "NB.esp:000002"]), row("Bandit camp", [DUNGEON], ["LAL.esp:000003"]),
            row("Inn", [CLAIM], ["LAL.esp:000004"]), {"label": "Random start", "infos": ["LAL.esp:000005"], "note": "special"}]
    assert statue_warnings(rows) == [
        {"info": "NB.esp:000001", "start": "Jail", "kind": WARN_CELL}, {"info": "NB.esp:000002", "start": "Jail", "kind": WARN_CELL},
        {"info": "LAL.esp:000003", "start": "Bandit camp", "kind": WARN_HERE}]


def test_vanilla_start_defers_until_mq101_and_gets_the_helgen_warning(monkeypatch):
    monkeypatch.setattr(start_claims, "STARTS", [start for start in STARTS if start[1] == "Vanilla start (Helgen)"])
    rows = start_claims.classify({"records": {start_claims.RUMORS: {"type": "QUST", "aliases": []}}, "plugins": []}, set(), set(), set())
    assert len(rows) == 1
    assert rows[0]["outcomes"] == [MQ101]
    assert statue_warnings(rows) == [
        {"info": "Alternate Start - Live Another Life.esp:00C70F", "start": "Vanilla start (Helgen)", "kind": WARN_HELGEN}]
    assert f"| {MQ101} | {WARN_HELGEN} |" in start_claims.markdown(rows, [], {rows[0]["label"]: WARN_HELGEN})


def test_mq101_warning_comes_from_the_outcome_not_the_start_label():
    assert statue_warnings([row("Another label", [MQ101])]) == [
        {"info": "Plugin.esp:000001", "start": "Another label", "kind": WARN_HELGEN}]


def test_a_start_locked_in_a_cell_gets_the_walls_warning_even_in_a_dungeon_location():
    label = sorted(IMPRISONED)[0]
    assert statue_warnings([row(label, [DUNGEON])])[0]["kind"] == WARN_CELL


def test_a_start_that_both_claims_and_defers_cannot_warn_exactly():
    with pytest.raises(ValueError, match="some places claim and some defer"):
        statue_warnings([row("Outlaw", [CLAIM, DUNGEON])])


def test_each_statue_info_chooses_exactly_one_start():
    infos = [info for *_, start_infos in STARTS for info in start_infos]
    assert infos and len(infos) == len(set(infos))
    assert all(start_infos for *_, start_infos in STARTS)
