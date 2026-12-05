"""Slot identity stays put when a domain is added, removed, or the table is reordered."""
import json
from pathlib import Path

from domain_slots import SlotError, accept, checkpoint_ids, evolve, live, load, parse, slot_of, token_id

HERE = Path(__file__).resolve().parent


def test_new_domain_sorting_first_keeps_slots():
    table = load()
    keys = live(table["domains"])
    newbie = "aaa-sorts-first"
    assert newbie < keys[0]
    updated = evolve(table["domains"], sorted([*keys, newbie]))
    assert [slot_of(updated, key) for key in keys] == list(range(len(keys)))
    assert slot_of(updated, newbie) == len(keys)
    assert token_id(slot_of(updated, keys[0])) == token_id(0)
    assert token_id(0) == "Elder Souls - Death.esp:0EB000"
    assert checkpoint_ids(0) == ("Elder Souls - Death - VIGILANT.esp:000800", "Elder Souls - Death - VIGILANT.esp:000801")


def test_remove_leaves_hole():
    table = load()
    keys = live(table["domains"])
    removed = keys[1]
    updated = evolve(table["domains"], [key for key in keys if key != removed])
    assert updated[1] == {"retired": removed}
    assert slot_of(updated, keys[0]) == 0
    assert slot_of(updated, keys[2]) == 2
    assert slot_of(updated, keys[-1]) == len(keys) - 1
    appended = evolve(updated, [key for key in keys if key != removed] + ["aaa-sorts-first"])
    assert appended[1] == {"retired": removed}
    assert slot_of(appended, "aaa-sorts-first") == len(keys)


def test_reordered_table_refused():
    raw = json.loads((HERE / "domain_slots.json").read_text(encoding="utf-8"))
    raw["domains"][0], raw["domains"][1] = raw["domains"][1], raw["domains"][0]
    try:
        parse(raw)
    except SlotError:
        refused = True
    else:
        refused = False
    assert refused
    try:
        accept(["alpha", "beta", "gamma"], ["beta", "alpha", "gamma"])
    except SlotError:
        moved = True
    else:
        moved = False
    assert moved


def test_reused_slot_refused():
    previous = ["alpha", {"retired": "beta"}, "gamma"]
    try:
        accept(previous, ["alpha", "delta", "gamma"])
    except SlotError:
        refused = True
    else:
        refused = False
    assert refused
    assert evolve(previous, ["alpha", "gamma", "delta"]) == ["alpha", {"retired": "beta"}, "gamma", "delta"]


def test_committed_table_matches_current_policy():
    policy = json.loads((HERE / "realm_policy.json").read_text(encoding="utf-8"))
    table = load()
    assert live(table["domains"]) == [domain["key"] for domain in policy["domains"]]
    assert live(table["recovery_owners"]) == [owner["key"] for owner in policy["recovery_owners"]]
    enabled = [domain["key"] for domain in policy["domains"]
               if domain.get("checkpoint") and domain["checkpoint"].get("enabled")]
    assert live(table["checkpoints"]) == enabled
    assert live(table["checkpoints"]) == ["vigilant-coldharbour"]
