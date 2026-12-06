#pragma once

#include <cstdint>
#include <mutex>
#include <unordered_map>

namespace waterfix
{
	struct Counts
	{
		std::uint64_t held{};
		std::uint64_t released{};
		std::uint64_t duplicate{};
		std::uint64_t missing{};
		std::uint64_t nullMaterial{};
		std::uint64_t live{};
	};

	class Ownership
	{
	public:
		template <class Retain, class Release>
		std::uintptr_t Hold(std::uintptr_t a_holder, std::uintptr_t a_material, Retain a_retain, Release a_release)
		{
			if (a_material) {
				a_retain(a_material);
			}
			std::uintptr_t previous{};
			{
				std::scoped_lock guard(_mutex);
				if (const auto found = _holders.find(a_holder); found != _holders.end()) {
					previous = found->second;
					_holders.erase(found);
					++_counts.duplicate;
				}
				if (a_material) {
					_holders.emplace(a_holder, a_material);
					++_counts.held;
				} else {
					++_counts.nullMaterial;
				}
			}
			ReleaseReference(previous, a_release);
			return previous;
		}

		template <class Original, class Release>
		auto Destroy(std::uintptr_t a_holder, Original a_original, Release a_release)
		{
			std::uintptr_t material{};
			{
				std::scoped_lock guard(_mutex);
				if (const auto found = _holders.find(a_holder); found != _holders.end()) {
					material = found->second;
					_holders.erase(found);
				} else {
					++_counts.missing;
				}
			}
			const auto result = a_original();
			ReleaseReference(material, a_release);
			return result;
		}

		Counts Snapshot() const
		{
			std::scoped_lock guard(_mutex);
			auto counts = _counts;
			counts.live = _holders.size();
			return counts;
		}

	private:
		template <class Release>
		void ReleaseReference(std::uintptr_t a_material, Release a_release)
		{
			if (a_material) {
				a_release(a_material);
				std::scoped_lock guard(_mutex);
				++_counts.released;
			}
		}

		mutable std::mutex _mutex;
		std::unordered_map<std::uintptr_t, std::uintptr_t> _holders;
		Counts _counts;
	};
}
