#include "Readiness.h"

using MenuReadiness::Mode;
using MenuReadiness::ParseMode;
using MenuReadiness::ShouldReveal;

static_assert(ParseMode("auto") == Mode::Auto);
static_assert(ParseMode("timed") == Mode::Timed);
static_assert(ParseMode("off") == Mode::Off);
static_assert(ParseMode("invalid") == Mode::Auto);
static_assert(!ShouldReveal(1249, 1000, Mode::Auto, false, 0));
static_assert(ShouldReveal(1250, 1000, Mode::Auto, false, 0));
static_assert(!ShouldReveal(100000, 1000, Mode::Auto, true, 0));
static_assert(!ShouldReveal(2249, 1000, Mode::Auto, true, 2000));
static_assert(ShouldReveal(2250, 1000, Mode::Auto, true, 2000));
static_assert(!ShouldReveal(2249, 2000, Mode::Auto, true, 1000));
static_assert(ShouldReveal(2250, 2000, Mode::Auto, true, 1000));
static_assert(!ShouldReveal(1999, 1000, Mode::Auto, true, 2000));
static_assert(!ShouldReveal(999, 1000, Mode::Auto, true, 500));
static_assert(!ShouldReveal(999, 1000, Mode::Timed, false, 0));
static_assert(ShouldReveal(1250, 1000, Mode::Timed, true, 0));
static_assert(!ShouldReveal(1249, 1000, Mode::Timed, true, 500));
static_assert(ShouldReveal(1000, 1000, Mode::Off, true, 0));
static_assert(ShouldReveal(1000, 1000, Mode::Off, false, 0));

int main() {}
