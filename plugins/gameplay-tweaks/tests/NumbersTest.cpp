#include "Numbers.h"

#include <cmath>
#include <cstdio>
#include <initializer_list>
#include <limits>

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
	using namespace GameplayNumbers;
	double setting = 0.5;
	for (auto text : { "nan", "NaN", "inf", "-inf", "infinity", "-infinity", "1e309", "1.0 trailing", "" }) {
		Expect(!ReadFinite(text, setting), "non-finite or malformed input is rejected");
		Expect(setting == 0.5, "invalid input preserves the existing field value");
	}
	Expect(ReadFinite("0.75", setting) && setting == 0.75, "shipped potion multiplier is preserved");
	Expect(!ReadFinite("nan", setting) && setting == 0.75, "invalid duplicate retains the last valid setting");
	Expect(!ReadFinite("+0.75", setting) && setting == 0.75, "leading plus keeps the existing from_chars rejection");
	Expect(!ReadFinite("1e-400", setting) && setting == 0.75, "underflow keeps the existing from_chars rejection");
	Expect(ReadFinite("-1.5", setting) && setting == -1.5, "finite negative values keep their existing meaning");
	Expect(ReadFinite("0", setting) && setting == 0.0, "finite zero keeps its existing meaning");
	Expect(ReadFinite("1.7976931348623157e308", setting), "largest finite double remains accepted");
	Expect(PotionGold(100, 0.75) == 75, "shipped multiplier keeps its original price");
	Expect(PotionGold(101, 0.75) == 75, "fractional price truncates as in the original");
	Expect(PotionGold(100, 0.0) == 1, "zero product keeps the original one-gold minimum");
	Expect(PotionGold(100, -1.0) == 1, "negative product keeps the original one-gold minimum");
	Expect(PotionGold(1, 0.5) == 1, "positive sub-gold product keeps the original one-gold minimum");
	Expect(PotionGold(1, 2147483647.75) == 2147483647, "last convertible fractional value truncates without overflow");
	Expect(PotionGold(1, std::nextafter(2147483648.0, 0.0)) == 2147483647, "last double below overflow keeps its truncated price");
	Expect(PotionGold(1, 2147483648.0) == 1, "first positive overflow matches the original managed conversion and clamp");
	Expect(PotionGold(2147483647, 1.0) == 2147483647, "largest representable price is preserved");
	Expect(PotionGold(2147483647, 2.0) == 1, "finite multiplier overflow matches the original price");
	Expect(PotionGold(100, std::numeric_limits<double>::max()) == 1, "overflowing finite product matches the original price");
	if (failures) return 1;
	std::puts("Gameplay Tweaks numeric boundary tests passed");
	return 0;
}
