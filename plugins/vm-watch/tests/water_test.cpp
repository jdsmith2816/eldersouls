// Offline fixture for WaterTrack.h: a holder keeps a plain pointer to a 0x180-byte block, the block is
// freed and handed to a victim, and the holder then writes 24 bytes at +0x100 as TESWaterNormals::Update
// does. The tracker must call the update stale before the write and name the function that freed the block.
// usage: vm-watch-water-test

#include "WaterTrack.h"

#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <intrin.h>
#include <thread>

using namespace vmwatch::water;

namespace
{
	int g_failures = 0;

#define CHECK(condition) \
	do { \
		if (!(condition)) { \
			std::printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #condition); \
			++g_failures; \
		} \
	} while (false)

	constexpr std::size_t kBlock = 0x180;
	constexpr std::size_t kScroll = 0x100;
	constexpr float       kPayload[6]{ 0.0070412443f, 0.012195793f, 0.97932309f, 0.99247426f, 0.042477008f, 0.96435755f };

	// One block that is handed out again as soon as it is free, as a size-class allocator does.
	struct Arena
	{
		alignas(16) std::uint8_t block[kBlock]{};
		bool                     used{ false };

		std::uint8_t* Allocate()
		{
			used = true;
			std::memset(block, 0, sizeof(block));
			return block;
		}
		void Free() { used = false; }
	};

	std::uintptr_t FunctionOf(const void* a_address)
	{
		DWORD64    base = 0;
		const auto entry = RtlLookupFunctionEntry(reinterpret_cast<DWORD64>(a_address), &base, nullptr);
		return entry ? base + entry->BeginAddress : 0;
	}

	__declspec(noinline) void* Here()
	{
		return _ReturnAddress();
	}

	std::uintptr_t g_freeFunction = 0;

	__declspec(noinline) Tracker::Freed FreeMaterial(Tracker& a_tracker, Arena& a_arena)
	{
		g_freeFunction = FunctionOf(Here());
		auto freed = a_tracker.Destroyed(reinterpret_cast<std::uintptr_t>(a_arena.block), CaptureStack());
		a_arena.Free();
		return freed;
	}

	// What the game does: three scroll offsets through the holder's pointer.
	__declspec(noinline) void WriteScroll(std::uintptr_t a_material)
	{
		std::memcpy(reinterpret_cast<void*>(a_material + kScroll), kPayload, sizeof(kPayload));
	}

	bool FreedBy(const Stack& a_stack, std::uintptr_t a_function)
	{
		for (std::uint16_t index = 0; index < a_stack.depth; ++index) {
			if (FunctionOf(a_stack.frames[index]) == a_function) {
				return true;
			}
		}
		return false;
	}

	void FreedBlockWrite()
	{
		Tracker        tracker;
		Arena          arena;
		const auto     holder = std::uintptr_t{ 0x1000 };
		const auto     material = reinterpret_cast<std::uintptr_t>(arena.Allocate());
		tracker.Created(material);

		auto verdict = tracker.Update(holder, material);
		CHECK(verdict.state == State::kLive && verdict.firstSight && verdict.birth == 1);
		WriteScroll(material);
		verdict = tracker.Update(holder, material);
		CHECK(verdict.state == State::kLive && !verdict.firstSight && verdict.staleUpdates == 0);

		const auto freed = FreeMaterial(tracker, arena);
		CHECK(freed.birth == 1 && freed.holders.size() == 1 && freed.holders[0] == holder);

		// The allocator hands the block to a victim whose own data is at +0x100.
		const auto          victim = arena.Allocate();
		const std::uint64_t typeInfo = 0x000001DCFE5A2C80;
		std::memcpy(victim + kScroll, &typeInfo, sizeof(typeInfo));
		CHECK(reinterpret_cast<std::uintptr_t>(victim) == material);

		verdict = tracker.Update(holder, material);
		CHECK(verdict.state == State::kFreed && Stale(verdict.state));
		CHECK(verdict.staleUpdates == 1 && verdict.birth == 1);
		CHECK(verdict.freed.thread == GetCurrentThreadId() && verdict.freed.depth > 0);
		CHECK(g_freeFunction != 0 && FreedBy(verdict.freed, g_freeFunction));

		WriteScroll(material);
		std::uint64_t now = 0;
		std::memcpy(&now, victim + kScroll, sizeof(now));
		CHECK(now != typeInfo);  // the victim's word is now two floats: the corruption the watch names
		CHECK(tracker.Update(holder, material).staleUpdates == 2);
		CHECK(tracker.Peek(holder).staleUpdates == 2);

		const auto counts = tracker.Count();
		CHECK(counts.created == 1 && counts.freed == 1 && counts.live == 0 && counts.holders == 1 && counts.dangling == 1 && counts.staleUpdates == 2);
	}

	void Lifetimes()
	{
		Tracker    tracker;
		const auto holder = std::uintptr_t{ 0x1000 };
		const auto material = std::uintptr_t{ 0x2000 };

		// A material that predates the hooks is unknown until it is freed.
		CHECK(tracker.Update(holder, material).state == State::kUntracked);
		CHECK(tracker.Destroyed(material, CaptureStack()).holders.size() == 1);
		CHECK(tracker.Update(holder, material).state == State::kFreed);

		// Another water material at the freed address is still not the holder's.
		tracker.Created(material);
		CHECK(tracker.Update(holder, material).state == State::kReplaced);

		// A new holder at the same address starts with what is there now.
		tracker.HolderDestroyed(holder);
		auto verdict = tracker.Update(holder, material);
		CHECK(verdict.state == State::kLive && verdict.firstSight);

		// A holder whose material changed is a new holder.
		tracker.Created(0x3000);
		verdict = tracker.Update(holder, 0x3000);
		CHECK(verdict.state == State::kLive && verdict.firstSight);
		CHECK(tracker.Destroyed(material, CaptureStack()).holders.empty());
		CHECK(tracker.Update(holder, 0x3000).state == State::kLive);

		// A material freed with no holder leaves nothing dangling; a holder that meets the address later sees it freed.
		CHECK(tracker.Update(0x4000, material).state == State::kFreed);
		CHECK(tracker.Peek(0x5000).state == State::kUntracked);

		Stack stack;
		CHECK(tracker.WasFreed(material, stack) && stack.depth > 0);
		CHECK(!tracker.WasFreed(0x3000, stack) && !tracker.WasFreed(0x6000, stack));

		// A holder keeps the stack of its own material's free when the address is freed again.
		Stack first, second;
		first.tick = 1;
		second.tick = 2;
		tracker.Created(0x7000);
		CHECK(tracker.Update(0x8000, 0x7000).state == State::kLive);
		CHECK(tracker.Destroyed(0x7000, first).holders.size() == 1);
		tracker.Created(0x7000);
		CHECK(tracker.Destroyed(0x7000, second).holders.empty());
		CHECK(tracker.Update(0x8000, 0x7000).freed.tick == 1);

		// A holder that first met a freed address is not counted again when the address is freed again.
		const auto dangling = tracker.Count().dangling;
		CHECK(tracker.Update(0x9000, 0x7000).state == State::kFreed);
		tracker.Created(0x7000);
		CHECK(tracker.Destroyed(0x7000, second).holders.empty());
		CHECK(tracker.Count().dangling == dangling);
	}

	void Threads()
	{
		Tracker           tracker;
		std::atomic<bool> stop{ false };
		std::thread       churn([&] {
            for (std::uintptr_t round = 0; !stop; ++round) {
                const auto material = 0x10000 + (round % 64) * kBlock;
                tracker.Created(material);
                tracker.Destroyed(material, CaptureStack());
            }
        });
		std::uint64_t stale = 0;
		for (std::uintptr_t round = 0; round < 200000; ++round) {
			stale += Stale(tracker.Update(0x1000 + round % 8, 0x10000 + (round % 64) * kBlock).state) ? 1 : 0;
		}
		stop = true;
		churn.join();
		CHECK(tracker.Count().staleUpdates == stale);
	}

	void Cost()
	{
		Tracker tracker;
		for (std::uintptr_t index = 0; index < 64; ++index) {
			tracker.Created(0x10000 + index * kBlock);
		}
		constexpr int kUpdates = 2'000'000;
		const auto    started = std::chrono::steady_clock::now();
		std::uint64_t live = 0;
		for (int index = 0; index < kUpdates; ++index) {
			const auto slot = static_cast<std::uintptr_t>(index % 8);
			live += tracker.Update(0x1000 + slot, 0x10000 + slot * kBlock).state == State::kLive ? 1 : 0;
			live += tracker.Peek(0x1000 + slot).state == State::kLive ? 1 : 0;
		}
		const auto ns = std::chrono::duration<double, std::nano>(std::chrono::steady_clock::now() - started).count() / kUpdates;
		CHECK(live == 2ull * kUpdates);
		std::printf("one hooked update (Update and Peek, uncontended): %.0f ns\n", ns);
	}
}

int main()
{
	FreedBlockWrite();
	Lifetimes();
	Threads();
	Cost();
	if (g_failures != 0) {
		std::printf("%d check(s) failed\n", g_failures);
		return 1;
	}
	std::printf("water tracker: a write into a freed and reused block is called stale before it lands, with the stack of the free\n");
	return 0;
}
