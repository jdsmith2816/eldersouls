#pragma once

#include <bit>
#include <cstdint>

namespace StealingTags
{
	inline constexpr std::uint32_t first = 0x00800000U;
	inline constexpr std::uint32_t last = 0x40000000U;

	constexpr std::uint32_t Next(std::uint32_t previous)
	{
		return previous < first || previous >= last ? first : previous + 1;
	}

	constexpr std::uint32_t Read(float value)
	{
		const auto bits = std::bit_cast<std::uint32_t>(value);
		return (bits & 0x7FFFFFFFU) == 0 ? 0 : bits;
	}
}
