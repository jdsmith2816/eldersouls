#pragma once

#include <cmath>
#include <cstdint>
#include <optional>

// The engine's bed test in TESFurniture::Activate (AE 17420, through AE 17410): the first furniture marker of the bed's
// loaded 3D has the sleep animation bit. A player activation that passes it opens the Sleep menu (AE 52490) without
// seating the player, so no sit event or furniture reference ever names the bed.
constexpr std::uint16_t kSleepMarker = 1 << 1;

inline bool OpensSleepMenu(bool furniture, std::optional<std::uint16_t> firstMarkerAnimation)
{
	return furniture && firstMarkerAnimation && (*firstMarkerAnimation & kSleepMarker);
}

// The player's cell and the game time when the player activated a bed.
struct BedActivation
{
	std::uint32_t cell;
	float gameDays;
};

// The Sleep menu pauses game time, so a sleep that the bed's menu starts begins within frames of the activation.
constexpr float kSleepWindowDays = 2.0F / (24.0F * 60.0F);

inline bool CreditsSleep(const BedActivation& bed, std::uint32_t playerCell, float sleepStartDays)
{
	return bed.cell == playerCell && std::abs(sleepStartDays - bed.gameDays) <= kSleepWindowDays;
}
