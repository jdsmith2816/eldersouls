#include "Ownership.h"
#include "WaterHookTarget.h"

#include <array>
#include <cstdio>
#include <cstdlib>
#include <thread>
#include <vector>

namespace
{
	void Check(bool a_ok)
	{
		if (!a_ok) {
			std::fputs("water ownership test failed\n", stderr);
			std::abort();
		}
	}

	void Bookkeeping()
	{
		waterfix::Ownership ownership;
		const auto hold = [&](std::uintptr_t a_holder, std::uintptr_t a_material) {
			return ownership.Hold(a_holder, a_material, [](auto) {}, [](auto) {});
		};
		const auto destroy = [&](std::uintptr_t a_holder) {
			std::uintptr_t released{};
			ownership.Destroy(a_holder, [] { return 0; }, [&](auto a_material) { released = a_material; });
			return released;
		};
		Check(hold(1, 100) == 0);
		Check(hold(2, 100) == 0);
		Check(ownership.Snapshot().held == 2 && ownership.Snapshot().live == 2);
		Check(hold(1, 200) == 100);
		Check(destroy(1) == 200);
		Check(destroy(1) == 0);
		Check(hold(1, 300) == 0);
		Check(hold(1, 300) == 300);
		Check(destroy(1) == 300);
		Check(destroy(2) == 100);
		Check(hold(3, 0) == 0);
		Check(destroy(3) == 0);
		Check(hold(4, 400) == 0);
		Check(hold(4, 0) == 400);
		const auto counts = ownership.Snapshot();
		Check(counts.held == 6 && counts.released == 6 && counts.live == 0);
		Check(counts.duplicate == 3 && counts.missing == 2 && counts.nullMaterial == 2);

		waterfix::Ownership lifetime;
		std::vector<int> events;
		int references = 1;
		const auto retain = [&](auto) { Check(references > 0); ++references; events.push_back(1); };
		const auto release = [&](auto) { Check(references > 1); --references; events.push_back(3); };
		lifetime.Hold(1, 100, retain, release);
		lifetime.Hold(1, 100, retain, release);
		Check(references == 2);
		const auto result = lifetime.Destroy(1, [&] {
			Check(lifetime.Snapshot().live == 0);
			Check(references == 2);
			events.push_back(2);
			return 42;
		}, release);
		Check(result == 42 && references == 1);
		Check(events == std::vector<int>{ 1, 1, 3, 2, 3 });

		lifetime.Hold(1, 200, [](auto) {}, [](auto) {});
		lifetime.Destroy(1, [&] {
			lifetime.Hold(1, 300, [](auto) {}, [](auto) {});
			return 0;
		}, [](auto a_material) { Check(a_material == 200); });
		Check(lifetime.Snapshot().live == 1);
		lifetime.Destroy(1, [] { return 0; }, [](auto a_material) { Check(a_material == 300); });
		Check(lifetime.Snapshot().live == 0);
	}

	void ConcurrentBookkeeping()
	{
		waterfix::Ownership ownership;
		std::vector<std::thread> threads;
		for (std::uintptr_t thread = 1; thread <= 4; ++thread) {
			threads.emplace_back([&, thread] {
				for (int cycle = 0; cycle < 1000; ++cycle) {
					Check(ownership.Hold(thread, thread + 10, [](auto) {}, [](auto) {}) == 0);
					ownership.Destroy(thread, [] { return 0; }, [&](auto a_material) { Check(a_material == thread + 10); });
				}
			});
		}
		for (auto& thread : threads) {
			thread.join();
		}
		const auto counts = ownership.Snapshot();
		Check(counts.held == 4000 && counts.released == 4000 && counts.live == 0);
		Check(counts.duplicate == 0 && counts.missing == 0);
	}

	int WatchTarget() { return 1; }
	int FixTarget() { return 2; }

	void HookTargets()
	{
		using namespace es::waterhooks;
		std::array<std::uint8_t, 128> image{};
		const auto base = reinterpret_cast<std::uintptr_t>(image.data());
		const auto engine = base + 64;
		const auto watchAddress = reinterpret_cast<std::uintptr_t>(&WatchTarget);
		const auto fixAddress = reinterpret_cast<std::uintptr_t>(&FixTarget);
		const ModuleRange watch{ watchAddress, watchAddress + 1 };
		const ModuleRange fix{ fixAddress, fixAddress + 1 };
		const auto call = [&](std::uintptr_t a_target) {
			image[0] = 0xE8;
			const auto displacement = static_cast<std::int32_t>(a_target - (base + 5));
			std::memcpy(image.data() + 1, &displacement, sizeof(displacement));
		};
		const auto relay = [&](std::uintptr_t a_target) {
			image[16] = 0xFF;
			image[17] = 0x25;
			std::memcpy(image.data() + 22, &a_target, sizeof(a_target));
			call(base + 16);
		};
		Check(!ModuleRange{}.Contains(0));
		Check(watch.Contains(watch.begin) && !watch.Contains(watch.end));
		Check(CallTarget(base) == 0);
		Check(LoadedModule(nullptr).Contains(watchAddress));
		Check(LoadedModule(L"WaterFixTestAbsentModule.dll").begin == 0);
		Check(CheckedTarget(0, engine, fix) == 0);
		Check(FunctionTarget(base, engine, { base, base + image.size() }) == 0);
		call(engine);
		Check(CheckedTarget(CallTarget(base), engine, watch) == engine);
		// Watch first: the fix keeps the watch target; the watch keeps the engine target.
		const auto watchPrevious = CheckedTarget(CallTarget(base), engine, fix);
		relay(watch.begin);
		const auto fixPrevious = CheckedTarget(CallTarget(base), engine, watch);
		Check(watchPrevious == engine && fixPrevious == watch.begin);
		Check(CheckedTarget(CallTarget(base), engine, fix) == 0);
		// Fix first: the watch keeps the fix target.
		call(engine);
		const auto fixFirstPrevious = CheckedTarget(CallTarget(base), engine, watch);
		relay(fix.begin);
		const auto watchSecondPrevious = CheckedTarget(CallTarget(base), engine, fix);
		Check(fixFirstPrevious == engine && watchSecondPrevious == fix.begin);
		Check(FunctionTarget(watch.begin, engine, watch) == watch.begin);
		Check(FunctionTarget(watch.end, engine, watch) == 0);
		Check(FunctionTarget(base + 16, engine, watch) == 0);
		Check(CheckedTarget(CallTarget(base), engine, {}) == 0);
		image[18] = 1; // not SKSE's RIP+0 relay
		Check(CheckedTarget(CallTarget(base), engine, fix) == 0);
		image[0] = 0xE9;
		Check(CallTarget(base) == 0);
		Check(CheckedTarget(1, engine, fix) == 0); // unreadable target refuses, not a crash
		image[40] = 0xE8;
		constexpr std::int32_t negative = -29;
		std::memcpy(image.data() + 41, &negative, sizeof(negative));
		Check(CallTarget(base + 40) == base + 16);
	}
}

int main()
{
	Bookkeeping();
	ConcurrentBookkeeping();
	HookTargets();
	std::puts("water ownership lifecycle and both peer-target orders passed");
}
