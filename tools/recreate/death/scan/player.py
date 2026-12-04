"""Distinguish player references from NPCs, horses, gear containers, and witnesses."""
import re

PLAYER_ALIAS = re.compile(r'(?:alias_)?player(?:ref|reference|alias|essential)?', re.I)
PLAYER_VALUE = re.compile(r'\bgetplayer\(|playerref|Skyrim\.esm:000014|alias\((?:player|playerref)\)', re.I)
ACTIVATOR = re.compile(r'\bakActionRef\b|\bakTriggerRef\b|\bWhodid\b', re.I)


def player_reference(value, records, activation_arguments=False):
    if isinstance(value, dict):
        key = value.get('form')
        alias = value.get('alias', -1)
        if alias >= 0:
            entry = next((item for item in records.get(key, {}).get('aliases', []) if item['index'] == alias), {})
            if entry.get('ALFR'):
                return entry['ALFR'] == 'Skyrim.esm:000014'
            return bool(PLAYER_ALIAS.fullmatch(entry.get('name', '')))
        return key == 'Skyrim.esm:000014'
    text = str(value)
    return bool(PLAYER_VALUE.search(text) or activation_arguments and ACTIVATOR.search(text))
