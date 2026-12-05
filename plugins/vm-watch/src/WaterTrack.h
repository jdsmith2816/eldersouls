// Lifetimes of water shader materials and of the objects that keep a plain pointer to one.
//
// TESWaterNormals stores the material of the first water object of its water type and holds no reference
// to it. The game writes three scroll offsets through that pointer every frame. This tracker says whether
// the material a holder points at is still the allocation the holder first saw, and who freed it if not.
// It has no game dependency: the hooks in WaterWatch.cpp feed it, and tests/water_test.cpp checks it.

#pragma once

#include <Windows.h>

#include <array>
#include <cstdint>
#include <mutex>
#include <unordered_map>
#include <vector>

namespace vmwatch::water
{
	struct Stack
	{
		std::array<void*, 32> frames{};
		std::uint16_t         depth{ 0 };
		std::uint32_t         thread{ 0 };
		std::uint64_t         tick{ 0 };
	};

	inline Stack CaptureStack() noexcept
	{
		Stack stack;
		stack.depth = RtlCaptureStackBackTrace(0, static_cast<DWORD>(stack.frames.size()), stack.frames.data(), nullptr);
		stack.thread = GetCurrentThreadId();
		stack.tick = GetTickCount64();
		return stack;
	}

	enum class State
	{
		kLive,       // the allocation the holder first saw
		kUntracked,  // created before the hooks, and not freed since
		kFreed,      // freed; the address belongs to the allocator or to whatever it was handed to
		kReplaced    // freed, and another water material now lives at the address
	};

	constexpr bool Stale(State a_state) noexcept
	{
		return a_state == State::kFreed || a_state == State::kReplaced;
	}

	struct Verdict
	{
		State         state{ State::kUntracked };
		bool          firstSight{ false };  // the first update of this holder with this material
		std::uint64_t birth{ 0 };           // the allocation the holder first saw; 0 when it predates the hooks
		std::uint64_t staleUpdates{ 0 };    // updates of this holder through a stale pointer, this one included
		Stack         freed;                // who freed it; set when the state is stale
	};

	class Tracker
	{
	public:
		// Returns the allocation's number, which counts from 1.
		std::uint64_t Created(std::uintptr_t a_material)
		{
			std::scoped_lock guard(_lock);
			return _live[a_material] = ++_births;
		}

		struct Freed
		{
			std::uint64_t               birth;    // 0 when the material predates the hooks
			std::vector<std::uintptr_t> holders;  // the holders that still point at this allocation
		};

		// A holder that points at this allocation keeps the stack of this free, whatever is freed at the
		// address afterwards.
		Freed Destroyed(std::uintptr_t a_material, const Stack& a_stack)
		{
			std::scoped_lock guard(_lock);
			Freed            freed{};
			if (const auto live = _live.find(a_material); live != _live.end()) {
				freed.birth = live->second;
				_live.erase(live);
			}
			_deaths[a_material] = a_stack;
			++_freed;
			for (auto& [address, holder] : _holders) {
				if (holder.material == a_material && holder.birth == freed.birth && !holder.freed) {
					holder.freed = true;
					holder.freedStack = a_stack;
					freed.holders.push_back(address);
				}
			}
			_dangling += freed.holders.size();
			return freed;
		}

		// Returns whether the holder was known.
		bool HolderDestroyed(std::uintptr_t a_holder)
		{
			std::scoped_lock guard(_lock);
			return _holders.erase(a_holder) != 0;
		}

		// The holder is about to write through a_material, or has just done so. A holder's material never
		// changes, so another material at a known holder address is a new holder there. A holder that first
		// meets an address with no live material and a recorded free starts out freed.
		Verdict Update(std::uintptr_t a_holder, std::uintptr_t a_material)
		{
			std::scoped_lock guard(_lock);
			Verdict          verdict;
			auto             holder = _holders.find(a_holder);
			if (holder == _holders.end() || holder->second.material != a_material) {
				Holder fresh{ a_material };
				if (const auto live = _live.find(a_material); live != _live.end()) {
					fresh.birth = live->second;
				} else if (const auto death = _deaths.find(a_material); death != _deaths.end()) {
					fresh.freed = true;
					fresh.freedStack = death->second;
				}
				holder = _holders.insert_or_assign(a_holder, fresh).first;
				verdict.firstSight = true;
			}
			verdict.birth = holder->second.birth;
			verdict.state = Classify(holder->second, verdict.freed);
			if (Stale(verdict.state)) {
				verdict.staleUpdates = ++holder->second.staleUpdates;
				++_staleUpdates;
			}
			return verdict;
		}

		// The same answer as Update for a known holder, without counting.
		Verdict Peek(std::uintptr_t a_holder) const
		{
			std::scoped_lock guard(_lock);
			Verdict          verdict;
			if (const auto holder = _holders.find(a_holder); holder != _holders.end()) {
				verdict.birth = holder->second.birth;
				verdict.state = Classify(holder->second, verdict.freed);
				verdict.staleUpdates = holder->second.staleUpdates;
			}
			return verdict;
		}

		// Whether a_material is the address of a freed water material that no live one occupies, with the
		// stack of the latest free there. For holders the tracker does not follow, such as TESWaterReflections.
		bool WasFreed(std::uintptr_t a_material, Stack& a_stack) const
		{
			std::scoped_lock guard(_lock);
			const auto       death = _deaths.find(a_material);
			if (death == _deaths.end() || _live.contains(a_material)) {
				return false;
			}
			a_stack = death->second;
			return true;
		}

		struct Counts
		{
			std::uint64_t created;
			std::uint64_t freed;
			std::uint64_t live;
			std::uint64_t holders;
			std::uint64_t dangling;      // holders that pointed at a material when it was freed
			std::uint64_t staleUpdates;  // writes through a stale pointer
		};

		Counts Count() const
		{
			std::scoped_lock guard(_lock);
			return { _births, _freed, _live.size(), _holders.size(), _dangling, _staleUpdates };
		}

	private:
		struct Holder
		{
			std::uintptr_t material{ 0 };
			std::uint64_t  birth{ 0 };
			std::uint64_t  staleUpdates{ 0 };
			bool           freed{ false };
			Stack          freedStack;
		};

		State Classify(const Holder& a_holder, Stack& a_freed) const
		{
			if (a_holder.freed) {
				a_freed = a_holder.freedStack;
				return _live.contains(a_holder.material) ? State::kReplaced : State::kFreed;
			}
			return a_holder.birth != 0 ? State::kLive : State::kUntracked;
		}

		mutable std::mutex                                _lock;
		std::unordered_map<std::uintptr_t, std::uint64_t> _live;    // material -> birth
		std::unordered_map<std::uintptr_t, Stack>         _deaths;  // material address -> its latest free
		std::unordered_map<std::uintptr_t, Holder>        _holders;
		std::uint64_t                                     _births{ 0 };
		std::uint64_t                                     _freed{ 0 };
		std::uint64_t                                     _dangling{ 0 };
		std::uint64_t                                     _staleUpdates{ 0 };
	};
}
