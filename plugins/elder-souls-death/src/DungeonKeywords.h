#pragma once

#include <cctype>
#include <string_view>

// GuardRecords builds FormList 0EA4AA from loaded keyword editor IDs that contain one of these
// fragments, case-insensitive. The native set uses the same rule at data load.
inline bool ContainsIgnoreCase(std::string_view text, std::string_view needle)
{
	if (needle.size() > text.size()) return false;
	for (std::size_t start = 0; start + needle.size() <= text.size(); ++start) {
		bool match = true;
		for (std::size_t i = 0; i < needle.size(); ++i) {
			const auto left = std::tolower(static_cast<unsigned char>(text[start + i]));
			const auto right = std::tolower(static_cast<unsigned char>(needle[i]));
			if (left != right) {
				match = false;
				break;
			}
		}
		if (match) return true;
	}
	return false;
}

inline bool IsDungeonEditorId(std::string_view edid)
{
	static constexpr std::string_view kinds[] = {
		"Dungeon", "Crypt", "Bandit", "AnimalDen", "Falmer", "VampireLair", "Warlock",
		"Dwarven", "Hagraven", "GiantCamp", "Forsworn", "Mine", "Cave", "Ruin", "Lair", "Hive", "Nest", "Tomb",
	};
	for (const auto kind : kinds) {
		if (ContainsIgnoreCase(edid, kind)) return true;
	}
	return false;
}
