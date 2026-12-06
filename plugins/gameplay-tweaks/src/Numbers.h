#pragma once

#include <charconv>
#include <cmath>
#include <cstdint>
#include <limits>
#include <string_view>

namespace GameplayNumbers
{
	inline bool ReadFinite(std::string_view a_text, double& a_value)
	{
		double parsed{};
		const auto* last = a_text.data() + a_text.size();
		const auto [end, error] = std::from_chars(a_text.data(), last, parsed);
		if (error != std::errc{} || end != last || !std::isfinite(parsed)) return false;
		a_value = parsed;
		return true;
	}

	inline std::int32_t PotionGold(std::int32_t a_value, double a_multiplier)
	{
		const auto scaled = static_cast<double>(a_value) * a_multiplier;
		constexpr auto upper = static_cast<double>(std::numeric_limits<std::int32_t>::max()) + 1.0;
		return scaled >= 1.0 && scaled < upper ? static_cast<std::int32_t>(scaled) : 1;
	}
}
