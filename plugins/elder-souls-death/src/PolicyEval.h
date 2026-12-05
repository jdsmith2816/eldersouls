#pragma once

#include <cstdint>
#include <span>

// The Papyrus realm-policy predicates, as a pure function of already-resolved quest and door state.
// A missing quest is not running and has no stage done. A missing door is not locked.
// residence_release windows ignore their end stages while testing whether the domain is blocked.
namespace PolicyEval
{
	enum class Class : std::uint8_t { Returnable, Locked, Conditional };

	struct Window
	{
		bool requireRunning{};
		bool running{};
		bool stageMatched{ true };
		bool hasEnds{};
		bool endMatched{};
		bool hasDoor{};
		bool doorLocked{};
		bool residenceRelease{};
	};

	inline bool WindowOpen(const Window& window, bool ignoreEnds)
	{
		if (window.requireRunning && !window.running) return false;
		if (!window.stageMatched) return false;
		if (!ignoreEnds && window.hasEnds && window.endMatched) return false;
		if (window.hasDoor && !window.doorLocked) return false;
		return true;
	}

	inline bool Blocked(Class classification, std::span<const Window> windows)
	{
		if (classification == Class::Returnable) return false;
		if (classification == Class::Locked || windows.empty()) return true;
		for (const auto& window : windows) {
			if (WindowOpen(window, window.residenceRelease)) return true;
		}
		return false;
	}

	inline bool Released(bool allowAfterRelease, bool anyEndDone, Class classification, std::span<const Window> windows)
	{
		return allowAfterRelease && anyEndDone && !Blocked(classification, windows);
	}

	inline bool OwnsRecovery(bool globalOwner, bool domainOwned, bool domainAliasOwns)
	{
		return globalOwner || (domainOwned && domainAliasOwns);
	}
}
