#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>
#include <random>

namespace SPID
{
	inline bool ChanceRequiresRoll(float chance)
	{
		return !(std::fabs(chance - 100.0f) <=
		         std::min(std::fabs(chance), 100.0f) * std::numeric_limits<float>::epsilon());
	}

	inline float ChanceFromWord(std::uint32_t word)
	{
		// Keep 4.4's float rounding, including a possible result of 100.
		return (static_cast<float>(word) / 4294967296.0f) * 100.0f;
	}

	inline float GenerateChance()
	{
		static std::mt19937 generator{ std::random_device{}() };
		return ChanceFromWord(static_cast<std::uint32_t>(generator()));
	}
}
