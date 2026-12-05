#include "SpeedState.h"

#include <cmath>
#include <cstdio>

namespace
{
	int failures{};
	void Expect(bool a_ok, const char* a_what)
	{
		if (!a_ok) {
			++failures;
			std::fprintf(stderr, "FAIL %s\n", a_what);
		}
	}
}

int main()
{
	using namespace HitStopSpeed;
	for (const auto slowdown : { normal, power, normal + 1.0f, power + 1.0f }) {
		State state;
		const Speeds original{ 0.0f, 1.25f };
		const Speeds slowed{ slowdown, slowdown };
		const auto timer = state.Begin(original, slowdown);
		Expect(state.Active(), "a hit owns an active slowdown");
		Expect(state.Finish(timer, slowed) == original, "expiry/save/pre-load restore both original base values");
		Expect(!state.Active(), "restoration ends the hit");
		Expect(state.Finish(timer, original) == original, "a second cleanup does not change speed");
		Expect(RecoverSaved(slowed) == Speeds{ 0.0f, 0.0f }, "an old save's paired slowdown is repaired");
		Expect(RecoverSaved(RecoverSaved(slowed)) == Speeds{ 0.0f, 0.0f }, "load repair is idempotent");

		const auto newTimer = state.Begin({ 0.8f, 1.1f }, slowdown);
		Expect(state.Finish(timer, slowed) == slowed, "a cancelled timer cannot touch a new hit after load");
		Expect(state.Active(), "a stale task cannot cancel the new hit");
		Expect(state.Finish(newTimer, slowed) == Speeds{ 0.8f, 1.1f }, "the new timer restores its own baseline");

		const auto changedTimer = state.Begin(original, slowdown);
		Expect(state.Finish(changedTimer, { 2.0f, slowdown }) == Speeds{ 2.0f, 1.25f }, "a different mod's base write survives cleanup per hand");
		Expect(RecoverSaved({ slowdown, 1.25f }) == Speeds{ slowdown, 1.25f }, "one matching hand is not the paired hitStop signature");
		const auto adjacent = std::nextafter(slowdown, 1.0f);
		Expect(RecoverSaved({ adjacent, adjacent }) == Speeds{ adjacent, adjacent }, "nearby values are not hitStop's exact signature");
	}
	for (const auto speed : { 0.0f, 0.5f, 0.8f, 1.0f, 1.25f, 2.0f }) {
		Expect(RecoverSaved({ speed, speed }) == Speeds{ speed, speed }, "legitimate saved speeds survive load");
	}
	if (failures) return 1;
	std::puts("hitStop speed lifecycle tests passed");
	return 0;
}
