#include "WriterWatch.h"

#include <Windows.h>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <share.h>

namespace
{
	alignas(16) std::array<std::uint64_t, 256> storage{};
	HANDLE releaseWriter{};

	__declspec(noinline) void Write(volatile std::uint64_t* a_slot)
	{
		a_slot[0] = 0x3DD18DCA3D71F8D2;
		a_slot[1] = 0x3F6FD60A3F539709;
		a_slot[2] = 0x3F3372633EB6770A;
	}

	DWORD WINAPI Hidden(void*)
	{
		using Hide = LONG (NTAPI*)(HANDLE, ULONG, PVOID, ULONG);
		const auto hide = reinterpret_cast<Hide>(GetProcAddress(GetModuleHandleW(L"ntdll.dll"), "NtSetInformationThread"));
		if (!hide || hide(GetCurrentThread(), 17, nullptr, 0) != 0) return 2;
		if (WaitForSingleObject(releaseWriter, 5000) != WAIT_OBJECT_0) return 3;
		Write(storage.data() + 32);
		return 0;
	}
}

int main(int a_argc, char** a_argv)
{
	const auto directory = a_argc > 1 ? std::filesystem::path(a_argv[1]) : std::filesystem::temp_directory_path() / "vmwatch-writer-test";
	if (!vmwatch::writer::Start(directory, 0)) return 10;
	const auto object = reinterpret_cast<std::uintptr_t>(storage.data());
	vmwatch::writer::Offer({ object, 0, 13 }, true);
	Write(storage.data() + 32);
	if (vmwatch::writer::Hits() != 3) {
		std::printf("immediate allocation writes captured=%llu\n", vmwatch::writer::Hits());
		return 11;
	}

	releaseWriter = CreateEventW(nullptr, TRUE, FALSE, nullptr);
	DWORD id = 0;
	const auto thread = CreateThread(nullptr, 0, Hidden, nullptr, 0, &id);
	if (!thread || !releaseWriter) return 12;
	bool armed = false;
	const auto deadline = GetTickCount64() + 5000;
	while (!armed && GetTickCount64() < deadline) {
		if (SuspendThread(thread) != DWORD(-1)) {
			CONTEXT context{}; context.ContextFlags = CONTEXT_DEBUG_REGISTERS;
			armed = GetThreadContext(thread, &context) && context.Dr0 == object + 0x100 && context.Dr1 == object + 0x108 && context.Dr2 == object + 0x110;
			ResumeThread(thread);
		}
		if (!armed) Sleep(1);
	}
	if (!armed) return 13;
	SetEvent(releaseWriter);
	if (WaitForSingleObject(thread, 5000) != WAIT_OBJECT_0) return 14;
	DWORD code = 0; GetExitCodeThread(thread, &code);
	CloseHandle(thread); CloseHandle(releaseWriter);
	if (code != 0 || vmwatch::writer::Hits() != 6 || vmwatch::writer::Dropped() != 0) return 15;
	const auto log = directory / ("writer-" + std::to_string(GetCurrentProcessId()) + ".log");
	for (;;) {
		FILE* file = _wfsopen(log.c_str(), L"r", _SH_DENYNO);
		unsigned writes = 0;
		if (file) {
			char line[32768];
			while (std::fgets(line, sizeof(line), file)) if (std::strncmp(line, "write ", 6) == 0) ++writes;
			std::fclose(file);
		}
		if (writes == 6) break;
		if (GetTickCount64() >= deadline) return 16;
		Sleep(1);
	}
	std::printf("captured all six writes across the complete 24-byte range; new hidden thread continued; log=%ls\n", log.c_str());
	return 0;
}
