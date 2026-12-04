// Checks the rules ESDeathNative.LastActivatedBed uses to credit a sleep to the bed the player activated: which
// activations open the Sleep menu, and which later sleeps that activation may credit. Every build of elder-souls-death
// runs it first; a failure stops the build.
#include "BedActivation.h"

#include <cstdio>

namespace
{
	int failures = 0;

	void Expect(bool ok, const char* what)
	{
		if (!ok) {
			++failures;
			std::fprintf(stderr, "FAIL %s\n", what);
		}
	}

	constexpr std::uint16_t kSit = 1 << 0, kLean = 1 << 2;
	constexpr float kMinute = 1.0F / (24.0F * 60.0F);
}

int main()
{
	Expect(OpensSleepMenu(true, kSleepMarker), "a bed whose first marker sleeps opens the Sleep menu");
	Expect(OpensSleepMenu(true, static_cast<std::uint16_t>(kSleepMarker | kSit)), "a first marker that can sit or sleep counts as a bed");
	Expect(!OpensSleepMenu(true, kSit), "a chair is not a bed");
	Expect(!OpensSleepMenu(true, kLean), "a lean marker is not a bed");
	Expect(!OpensSleepMenu(true, std::nullopt), "furniture without loaded markers is not a bed");
	Expect(!OpensSleepMenu(false, kSleepMarker), "a sleep marker on a non-furniture base is not a bed");

	const BedActivation inn{ 0x16A0B, 214.25F };
	Expect(CreditsSleep(inn, 0x16A0B, 214.25F), "a sleep at the activation's game time is credited");
	Expect(CreditsSleep(inn, 0x16A0B, 214.25F + kMinute), "a sleep one game minute later is credited");
	Expect(!CreditsSleep(inn, 0x16A0B, 214.25F + 3 * kMinute), "a sleep three game minutes later is stale");
	Expect(!CreditsSleep(inn, 0x16A0B, 214.25F + 1.0F / 24.0F), "a sleep an hour after a cancelled Sleep menu is stale");
	Expect(!CreditsSleep(inn, 0x16A0C, 214.25F), "a sleep in another cell is not credited to the bed");

	if (failures) return 1;
	std::printf("Bed activation rules: sleep-marker furniture only, same cell, within %.0f game minutes\n", kSleepWindowDays / kMinute);
	return 0;
}
