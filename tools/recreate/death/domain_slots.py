"""Append-only realm identity.

A domain's saved index, warning token, recovery-owner flag, and checkpoint FormIDs are slots in
domain_slots.json. They are not positions in a key-sorted list. The generator appends a new key,
leaves a removed key's slot as a retired hole, and refuses a reordered table or a reused hole.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
TABLE_PATH = HERE / "domain_slots.json"
TOKEN_BASE = 0xEB000
CHECKPOINT_BASE = 0xEA500
FLAME_BASE = 0xEA600
VIGILANT_PLUGIN = "Elder Souls - Death - VIGILANT.esp"
VIGILANT_BRAZIER = 0x800
VIGILANT_FLAME = 0x801
SLOT_LIMIT = 128


class SlotError(ValueError):
    """A key moved, a retired slot was reused, or the committed table was reordered."""


def live(entries: list) -> list[str]:
    return [entry for entry in entries if isinstance(entry, str)]


def slot_of(entries: list, key: str) -> int:
    for index, entry in enumerate(entries):
        if entry == key:
            return index
    raise SlotError(f"No slot for {key}")


def token_id(slot: int) -> str:
    return f"Elder Souls - Death.esp:{TOKEN_BASE + slot:06X}"


def checkpoint_ids(slot: int) -> tuple[str, str]:
    # Slot 0 is vigilant-coldharbour. The placement cannot stay in the core: the cell is Vigilant's,
    # and a light plugin cannot use 0xEA500. Later slots stay in the core until a placement exists.
    if slot == 0:
        return (f"{VIGILANT_PLUGIN}:{VIGILANT_BRAZIER:06X}", f"{VIGILANT_PLUGIN}:{VIGILANT_FLAME:06X}")
    return (
        f"Elder Souls - Death.esp:{CHECKPOINT_BASE + slot:06X}",
        f"Elder Souls - Death.esp:{FLAME_BASE + slot:06X}",
    )


def _key(entry) -> str:
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict) and set(entry) == {"retired"} and isinstance(entry["retired"], str):
        return entry["retired"]
    raise SlotError(f"Illegal slot entry: {entry!r}")


def _parse_entries(entries, name: str) -> list:
    if not isinstance(entries, list):
        raise SlotError(f"{name} must be a list")
    parsed = []
    seen = set()
    for entry in entries:
        key = _key(entry)
        if key in seen:
            raise SlotError(f"Duplicate {name} key {key}")
        seen.add(key)
        parsed.append(key if isinstance(entry, str) else {"retired": key})
    return parsed


def canonical(table: dict) -> str:
    body = {
        "domains": table["domains"],
        "recovery_owners": table["recovery_owners"],
        "checkpoints": table["checkpoints"],
    }
    return json.dumps(body, indent=2) + "\n"


def seal_of(table: dict) -> str:
    return hashlib.sha256(canonical(table).encode("utf-8")).hexdigest()


def parse(raw: dict) -> dict:
    """Read a table payload. A reordered or edited list fails the seal."""
    if not isinstance(raw, dict):
        raise SlotError("Slot table must be an object")
    table = {
        "domains": _parse_entries(raw.get("domains"), "domains"),
        "recovery_owners": _parse_entries(raw.get("recovery_owners"), "recovery_owners"),
        "checkpoints": _parse_entries(raw.get("checkpoints"), "checkpoints"),
    }
    if raw.get("seal") != seal_of(table):
        raise SlotError("Reordered slot table")
    return table


def load(path: Path = TABLE_PATH) -> dict:
    return parse(json.loads(path.read_text(encoding="utf-8")))


def save(table: dict, path: Path = TABLE_PATH) -> None:
    payload = {
        "domains": table["domains"],
        "recovery_owners": table["recovery_owners"],
        "checkpoints": table["checkpoints"],
        "seal": seal_of(table),
    }
    text = json.dumps(payload, indent=2) + "\n"
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        return
    path.write_text(text, encoding="utf-8")


def evolve(entries: list, keys: list[str]) -> list:
    """Next list. Existing keys keep their slots. Missing keys become holes. New keys append."""
    if len(keys) != len(set(keys)):
        raise SlotError("Duplicate key")
    wanted = set(keys)
    known = set()
    result = []
    for entry in entries:
        key = _key(entry)
        known.add(key)
        if isinstance(entry, str):
            result.append(entry if key in wanted else {"retired": key})
        else:
            result.append(key if key in wanted else {"retired": key})
    for key in keys:
        if key not in known:
            result.append(key)
    if len(result) > SLOT_LIMIT:
        raise SlotError(f"Slot span {len(result)} exceeds {SLOT_LIMIT}")
    return result


def accept(previous: list, proposed: list) -> None:
    """Refuse a proposed list that reorders a key or reuses a retired slot."""
    if len(proposed) < len(previous):
        raise SlotError("A slot table cannot drop a slot")
    seen = set()
    for index, old in enumerate(previous):
        old_key = _key(old)
        new_key = _key(proposed[index])
        if old_key != new_key:
            kind = "Reused retired slot" if not isinstance(old, str) else "Reordered slot table"
            raise SlotError(f"{kind} {index}: {old_key} became {new_key}")
        if isinstance(old, dict) and not isinstance(proposed[index], (str, dict)):
            raise SlotError(f"Reused retired slot {index}")
        seen.add(old_key)
    for entry in proposed[len(previous):]:
        if not isinstance(entry, str):
            raise SlotError("Only a new key can be appended")
        if entry in seen:
            raise SlotError(f"Reused key {entry}")
        seen.add(entry)


def sync(domains: list[str], recovery_owners: list[str], checkpoints: list[str],
         path: Path = TABLE_PATH) -> dict:
    """Evolve the committed table to the given keys and write it if it changed."""
    table = load(path)
    proposed = {
        "domains": evolve(table["domains"], domains),
        "recovery_owners": evolve(table["recovery_owners"], recovery_owners),
        "checkpoints": evolve(table["checkpoints"], checkpoints),
    }
    accept(table["domains"], proposed["domains"])
    accept(table["recovery_owners"], proposed["recovery_owners"])
    accept(table["checkpoints"], proposed["checkpoints"])
    save(proposed, path)
    return proposed


def order_by_slots(records, entries: list, key_fn) -> list:
    """Existing records in slot order, then records the table has not seen, in key order."""
    by_key = {key_fn(record): record for record in records}
    ordered = []
    seen = set()
    for entry in entries:
        if isinstance(entry, str) and entry in by_key:
            ordered.append(by_key[entry])
            seen.add(entry)
    fresh = [record for record in records if key_fn(record) not in seen]
    fresh.sort(key=key_fn)
    return ordered + fresh
