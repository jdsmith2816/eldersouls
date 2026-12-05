#pragma once

#include <array>
#include <cstdint>
#include <optional>

namespace HitStopSpeed
{
	using Speeds = std::array<float, 2>;
	inline constexpr float normal = -0.85f;
	inline constexpr float power = -0.9f;

	constexpr bool IsSignature(float a_speed)
	{
		return a_speed == normal || a_speed == power ||
		       a_speed == normal + 1.0f || a_speed == power + 1.0f;
	}

	constexpr Speeds RecoverSaved(Speeds a_current)
	{
		// hitStop writes the same base value to both hands. Do not infer ownership from an effective value.
		if (a_current[0] == a_current[1] && IsSignature(a_current[0])) {
			return { 0.0f, 0.0f };
		}
		return a_current;
	}

	class State
	{
	public:
		bool Active() const { return hit.has_value(); }
		std::uint64_t Token() const { return generation; }
		bool IsCurrent(std::uint64_t a_token) const { return hit && a_token == generation; }

		std::uint64_t Begin(Speeds a_original, float a_applied)
		{
			hit = Hit{ a_original, a_applied };
			return ++generation;
		}

		Speeds Finish(std::uint64_t a_token, Speeds a_current)
		{
			if (IsCurrent(a_token)) {
				for (std::size_t hand = 0; hand < a_current.size(); ++hand) {
					if (a_current[hand] == hit->applied) {
						a_current[hand] = hit->original[hand];
					}
				}
				hit.reset();
			}
			return a_current;
		}

	private:
		struct Hit
		{
			Speeds original;
			float applied;
		};
		std::optional<Hit> hit;
		std::uint64_t generation{};
	};
}
