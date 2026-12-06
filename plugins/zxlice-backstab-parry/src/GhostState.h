#pragma once

#include <optional>

namespace BackstabGhost
{
	class State
	{
	public:
		std::optional<bool> Sync(bool active, bool alreadyGhost)
		{
			if (!active) return Reset();
			if (phase == Phase::inactive || phase == Phase::suspended) {
				phase = alreadyGhost ? Phase::preserved : Phase::owned;
				if (!alreadyGhost) return true;
			}
			return {};
		}

		std::optional<bool> Suspend()
		{
			if (phase != Phase::owned) return {};
			phase = Phase::suspended;
			return false;
		}

		std::optional<bool> Reset()
		{
			const bool owned = phase == Phase::owned;
			phase = Phase::inactive;
			return owned ? std::optional<bool>{ false } : std::nullopt;
		}

	private:
		enum class Phase { inactive, preserved, owned, suspended };
		Phase phase{ Phase::inactive };
	};
}
