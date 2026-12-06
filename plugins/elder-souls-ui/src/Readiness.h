#pragma once

#include <algorithm>
#include <cstdint>
#include <string_view>

namespace MenuReadiness
{
	enum class Mode { Auto, Timed, Off };
	constexpr std::uint64_t kTimedHoldMs = 250;

	constexpr Mode ParseMode(std::string_view a_mode)
	{
		if (a_mode == "timed") {
			return Mode::Timed;
		}
		if (a_mode == "off") {
			return Mode::Off;
		}
		return Mode::Auto;
	}

	constexpr bool ShouldReveal(std::uint64_t a_now, std::uint64_t a_menuOpened, Mode a_mode, bool a_renderer, std::uint64_t a_effectsFrame)
	{
		if (a_mode == Mode::Off) {
			return true;
		}
		if (a_mode == Mode::Timed || !a_renderer) {
			return a_now >= a_menuOpened && a_now - a_menuOpened >= kTimedHoldMs;
		}
		const auto start = std::max(a_menuOpened, a_effectsFrame);
		return a_effectsFrame != 0 && a_now >= start && a_now - start >= kTimedHoldMs;
	}
}
