#pragma once

#include <Windows.h>
#include <Psapi.h>

#include <array>
#include <cstdint>
#include <cstring>

namespace es::waterhooks
{
	struct ModuleRange
	{
		std::uintptr_t begin{};
		std::uintptr_t end{};

		constexpr bool Contains(std::uintptr_t a_address) const noexcept
		{
			return begin != 0 && a_address >= begin && a_address < end;
		}
	};

	inline ModuleRange LoadedModule(const wchar_t* a_name)
	{
		const auto module = GetModuleHandleW(a_name);
		MODULEINFO info{};
		if (!module || !K32GetModuleInformation(GetCurrentProcess(), module, &info, sizeof(info))) {
			return {};
		}
		const auto base = reinterpret_cast<std::uintptr_t>(info.lpBaseOfDll);
		return { base, base + info.SizeOfImage };
	}

	inline bool Read(std::uintptr_t a_address, void* a_out, std::size_t a_size)
	{
		SIZE_T copied{};
		return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<const void*>(a_address), a_out, a_size, &copied) && copied == a_size;
	}

	// SKSE's five-byte call reaches a fourteen-byte FF25 relay, not the DLL itself.
	inline std::uintptr_t CallTarget(std::uintptr_t a_site)
	{
		std::array<std::uint8_t, 5> call{};
		if (!Read(a_site, call.data(), call.size()) || call[0] != 0xE8) {
			return 0;
		}
		std::int32_t displacement{};
		std::memcpy(&displacement, call.data() + 1, sizeof(displacement));
		return a_site + 5 + displacement;
	}

	inline std::uintptr_t FunctionTarget(std::uintptr_t a_target, std::uintptr_t a_engine, ModuleRange a_peer)
	{
		if (a_target == a_engine) {
			return a_target;
		}
		MEMORY_BASIC_INFORMATION page{};
		if (!a_peer.Contains(a_target) || !VirtualQuery(reinterpret_cast<const void*>(a_target), &page, sizeof(page)) ||
			page.State != MEM_COMMIT || (page.Protect & (PAGE_GUARD | PAGE_NOACCESS))) {
			return 0;
		}
		const auto protection = page.Protect & 0xFF;
		return protection == PAGE_EXECUTE || protection == PAGE_EXECUTE_READ ||
			protection == PAGE_EXECUTE_READWRITE || protection == PAGE_EXECUTE_WRITECOPY ? a_target : 0;
	}

	inline std::uintptr_t CheckedTarget(std::uintptr_t a_target, std::uintptr_t a_engine, ModuleRange a_peer)
	{
		if (const auto direct = FunctionTarget(a_target, a_engine, a_peer)) {
			return direct;
		}
		if (!a_target || !a_peer.begin) {
			return 0;
		}
		std::array<std::uint8_t, 14> relay{};
		if (!Read(a_target, relay.data(), relay.size()) || relay[0] != 0xFF || relay[1] != 0x25 ||
			relay[2] || relay[3] || relay[4] || relay[5]) {
			return 0;
		}
		std::uintptr_t destination{};
		std::memcpy(&destination, relay.data() + 6, sizeof(destination));
		return FunctionTarget(destination, 0, a_peer);
	}
}
