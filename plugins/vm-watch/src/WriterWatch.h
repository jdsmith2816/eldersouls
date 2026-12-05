#pragma once

#include <cstdint>
#include <filesystem>

namespace vmwatch::writer
{
	struct Target
	{
		std::uintptr_t object;
		std::uint64_t handle;
		std::uint32_t variable;
	};

	bool Start(const std::filesystem::path& a_directory, std::uintptr_t a_gameBase);
	void Offer(Target a_target, bool a_allocation = false) noexcept;
	std::uint32_t PreferredForm() noexcept;
	std::uint64_t Hits() noexcept;
	std::uint64_t Dropped() noexcept;
}
