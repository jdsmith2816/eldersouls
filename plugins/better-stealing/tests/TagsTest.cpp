#include "Tags.h"

#include <cmath>
#include <cstdio>
#include <initializer_list>
#include <xmmintrin.h>

namespace
{
	int failures{};
	void Expect(bool ok, const char* message)
	{
		if (!ok) { ++failures; std::fprintf(stderr, "FAIL %s\n", message); }
	}

	__declspec(noinline) float EngineRoundTrip(float value)
	{
		return value == 0.0F ? 0.0F : value;
	}
}

int main()
{
	using namespace StealingTags;
	Expect(Next(0) == first, "the first tag is a normal float");
	Expect(Next(first) == first + 1, "successive transfers receive distinct tags");
	Expect(Next(last - 1) == last, "the last tag is usable");
	Expect(Next(last) == first, "tag allocation wraps to a normal float");
	Expect(Read(-0.0F) == 0 && Read(0.0F) == 0, "both signed zeros mean no tag");
	const auto control = _mm_getcsr();
	for (const auto mode : { control & ~0x8040U, control | 0x8040U }) {
		_mm_setcsr(mode);
		for (const auto tag : { first, first + 1, last - 1, last }) {
			const auto value = std::bit_cast<float>(tag);
			Expect(std::isnormal(value), "allocated tags never use denormals or NaNs");
			Expect((tag & 0x80000000U) == 0, "allocated tags never use another mod's sign-bit range");
			Expect(Read(EngineRoundTrip(value)) == tag, "engine zero comparisons preserve transfer identity with DAZ and FTZ on or off");
		}
		for (const auto legacy : { 1U, 0x007FFFFFU, 0x00800000U, 0x12345678U, 0x40000000U }) {
			Expect(Read(std::bit_cast<float>(legacy)) == legacy, "saved tags from the original and previous builds preserve their exact bits under either MXCSR mode");
		}
		Expect(Read(EngineRoundTrip(std::bit_cast<float>(1U))) == ((mode & 0x40U) ? 0U : 1U), "the denormal negative control proves the engine zero comparison changes under DAZ");
	}
	_mm_setcsr(control);
	if (failures) return 1;
	std::puts("Better Stealing transfer tag tests passed");
	return 0;
}
