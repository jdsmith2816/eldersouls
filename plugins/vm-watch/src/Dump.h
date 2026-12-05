#pragma once

// Dumps of the running process, written by the process itself.

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <filesystem>
#include <utility>
#include <vector>

#include <Windows.h>

#include <DbgHelp.h>

namespace vmwatch
{
	struct DumpResult
	{
		bool          ok{ false };
		std::uint32_t error{ 0 };
		std::uint64_t bytes{ 0 };
		double        milliseconds{ 0 };
	};

	namespace detail
	{
		struct DumpRegions
		{
			std::vector<std::pair<std::uint64_t, std::uint32_t>> list;
			std::size_t                                          next{ 0 };
		};

		inline BOOL CALLBACK DumpCallback(PVOID a_regions, PMINIDUMP_CALLBACK_INPUT a_input, PMINIDUMP_CALLBACK_OUTPUT a_output)
		{
			auto& regions = *static_cast<DumpRegions*>(a_regions);
			switch (a_input->CallbackType) {
			case MemoryCallback:
				if (regions.next == regions.list.size()) {
					return FALSE;
				}
				a_output->MemoryBase = regions.list[regions.next].first;
				a_output->MemorySize = regions.list[regions.next].second;
				++regions.next;
				return TRUE;
			case CancelCallback:
				a_output->Cancel = FALSE;
				a_output->CheckCancel = FALSE;
				return TRUE;
			// Every other callback keeps the output dbghelp prepared. A status of S_FALSE at
			// IsProcessSnapshotCallback would declare the process handle a snapshot.
			default:
				return TRUE;
			}
		}
	}

	// The small dump holds every thread's stack, the memory those stacks point into and the readable memory
	// within a_window bytes on each side of a_focus. The full dump (a_window 0) holds all of the process's
	// memory, so the bytes found in a slot can be searched for where they came from.
	inline DumpResult WriteProcessDump(const std::filesystem::path& a_path, std::uintptr_t a_focus, std::uint64_t a_window)
	{
		const bool          full = a_window == 0;
		detail::DumpRegions regions;
		if (!full) {
			const auto               begin = a_focus > a_window ? a_focus - a_window : 0;
			const auto               end = a_focus + a_window;
			MEMORY_BASIC_INFORMATION info;
			for (std::uint64_t at = begin; at < end && VirtualQuery(reinterpret_cast<void*>(at), &info, sizeof(info)) != 0;) {
				const auto base = reinterpret_cast<std::uint64_t>(info.BaseAddress);
				const auto regionBegin = std::max(at, base);
				const auto regionEnd = std::min<std::uint64_t>(end, base + info.RegionSize);
				if (info.State == MEM_COMMIT && (info.Protect & (PAGE_NOACCESS | PAGE_GUARD)) == 0 && regionEnd > regionBegin) {
					regions.list.emplace_back(regionBegin, static_cast<std::uint32_t>(regionEnd - regionBegin));
				}
				at = base + info.RegionSize;
			}
		}
		DumpResult result;
		const auto file = CreateFileW(a_path.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
		if (file == INVALID_HANDLE_VALUE) {
			result.error = GetLastError();
			return result;
		}
		const auto type = full ?
		                      MiniDumpWithFullMemory | MiniDumpWithFullMemoryInfo | MiniDumpWithHandleData | MiniDumpWithThreadInfo | MiniDumpWithUnloadedModules :
		                      MiniDumpWithIndirectlyReferencedMemory | MiniDumpWithThreadInfo | MiniDumpWithUnloadedModules;
		MINIDUMP_CALLBACK_INFORMATION callback{ detail::DumpCallback, &regions };
		const auto                    started = std::chrono::steady_clock::now();
		result.ok = MiniDumpWriteDump(GetCurrentProcess(), GetCurrentProcessId(), file, static_cast<MINIDUMP_TYPE>(type), nullptr, nullptr, full ? nullptr : &callback) != FALSE;
		result.error = result.ok ? 0 : GetLastError();
		result.milliseconds = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - started).count();
		LARGE_INTEGER size{};
		GetFileSizeEx(file, &size);
		result.bytes = static_cast<std::uint64_t>(size.QuadPart);
		CloseHandle(file);
		return result;
	}
}
