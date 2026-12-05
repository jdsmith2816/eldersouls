#include "WriterWatch.h"
#include "Scan.h"

#include <Windows.h>
#include <TlHelp32.h>

#include <algorithm>
#include <cwchar>
#include <share.h>
#include <array>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <thread>

namespace vmwatch::writer
{
	namespace
	{
		constexpr std::size_t kMaxWatches = 8192;
		constexpr std::size_t kEvents = 256;
		constexpr DWORD kArmException = 0xE0455357;
		constexpr DWORD64 kControl = 0x99990055;
		constexpr std::array<std::uint32_t, 4> kForms{ 0x000B2857, 0x186A54E7, 0x1863A73B, 0x7C60072D };

		struct Watch
		{
			Target target{};
			std::uintptr_t slot{};
			std::uint64_t opened{};
			std::atomic<bool> dead{ false };
			std::atomic<bool> ready{ false };
		};

		struct Event
		{
			std::atomic<unsigned> ready{ 0 };
			DWORD thread{};
			DWORD mask{};
			std::uint64_t tick{};
			Target target{};
			CONTEXT context{};
			std::array<std::uintptr_t, 32> frames{};
			std::uint32_t depth{};
			std::array<std::uint8_t, 0x180> object{};
			std::array<std::uint8_t, 32> payload{};
			std::array<std::uint8_t, 0x2000> code{};
			std::uintptr_t function{};
			std::uint32_t codeSize{};
		};

		struct Thread
		{
			HANDLE handle{};
			DWORD id{};
			DWORD64 original[6]{};
			Watch* watch{};
		};

		Watch g_watches[kMaxWatches];
		Event g_events[kEvents];
		std::atomic<std::size_t> g_watchCount{};
		std::atomic<std::uint64_t> g_count{};
		std::atomic<std::uint64_t> g_dropped{};
		std::atomic<Watch*> g_current{};
		std::atomic_flag g_offering{};
		std::atomic<bool> g_started{};
		std::atomic<unsigned> g_preferred{};
		std::uintptr_t g_base{};
		FILE* g_log{};
		DWORD g_worker{};
		thread_local Watch* g_localWatch{};

		bool Read(void* a_out, std::uintptr_t a_source, std::size_t a_size) noexcept
		{
			return SafeCopy(a_out, a_source, a_size);
		}

		void Set(CONTEXT& a_context, Watch& a_watch) noexcept
		{
			a_context.ContextFlags |= CONTEXT_DEBUG_REGISTERS;
			a_context.Dr0 = a_watch.slot;
			a_context.Dr1 = a_watch.slot + 8;
			a_context.Dr2 = a_watch.slot + 16;
			a_context.Dr3 = a_watch.target.object;
			a_context.Dr6 = 0;
			a_context.Dr7 = kControl;
		}

		bool Matches(const CONTEXT& a_context, const Watch& a_watch) noexcept
		{
			return a_context.Dr0 == a_watch.slot && a_context.Dr1 == a_watch.slot + 8 &&
			       a_context.Dr2 == a_watch.slot + 16 && a_context.Dr3 == a_watch.target.object;
		}

		bool Setter(std::uintptr_t a_rip) noexcept
		{
			return a_rip > g_base + 0x14259F0 && a_rip <= g_base + 0x1425D78;
		}

		void Unwind(Event& a_event) noexcept
		{
			__try {
				auto context = a_event.context;
				for (auto& frame : a_event.frames) {
					if (!context.Rip) break;
					frame = context.Rip;
					++a_event.depth;
					DWORD64 base = 0;
					const auto function = RtlLookupFunctionEntry(context.Rip, &base, nullptr);
					if (function) {
						PVOID data = nullptr;
						DWORD64 establisher = 0;
						RtlVirtualUnwind(UNW_FLAG_NHANDLER, base, context.Rip, function, &context, &data, &establisher, nullptr);
					} else {
						if (!Read(&context.Rip, context.Rsp, sizeof(context.Rip))) break;
						context.Rsp += 8;
					}
				}
			} __except (EXCEPTION_EXECUTE_HANDLER) {
			}
		}

		LONG CALLBACK Trap(EXCEPTION_POINTERS* a_info)
		{
			auto& context = *a_info->ContextRecord;
			if (a_info->ExceptionRecord->ExceptionCode == kArmException &&
			    a_info->ExceptionRecord->NumberParameters == 1 &&
			    a_info->ExceptionRecord->ExceptionInformation[0] == reinterpret_cast<ULONG_PTR>(&g_current)) {
				if (auto watch = g_current.load(std::memory_order_acquire); watch && !(context.Dr7 & 0xFF)) {
					Set(context, *watch);
					g_localWatch = watch;
				}
				return EXCEPTION_CONTINUE_EXECUTION;
			}
			if (a_info->ExceptionRecord->ExceptionCode != EXCEPTION_SINGLE_STEP || !(context.Dr6 & 15)) {
				return EXCEPTION_CONTINUE_SEARCH;
			}
			Watch* watch = g_localWatch;
			if (!watch || !Matches(context, *watch)) {
				watch = nullptr;
				const auto count = std::min(g_watchCount.load(std::memory_order_acquire), kMaxWatches);
				for (std::size_t index = count; index-- > 0;) {
					if (g_watches[index].ready.load(std::memory_order_acquire) && Matches(context, g_watches[index])) {
						watch = &g_watches[index];
						g_localWatch = watch;
						break;
					}
				}
			}
			if (!watch) return EXCEPTION_CONTINUE_SEARCH;
			const auto mask = static_cast<DWORD>(context.Dr6 & 15);
			context.Dr6 &= ~DWORD64{ 15 };
			if (watch->dead.load(std::memory_order_acquire)) {
				context.Dr7 &= ~DWORD64{ 0xFF };
				return EXCEPTION_CONTINUE_EXECUTION;
			}
			if ((mask & 8) && context.Rip > g_base + 0x1422190 && context.Rip <= g_base + 0x14221FC) {
				watch->dead.store(true, std::memory_order_release);
				context.Dr7 &= ~DWORD64{ 0xFF };
				return EXCEPTION_CONTINUE_EXECUTION;
			}
			if (!(mask & 7) || Setter(context.Rip)) return EXCEPTION_CONTINUE_EXECUTION;
			const auto sequence = g_count.fetch_add(1, std::memory_order_relaxed);
			auto& event = g_events[sequence % kEvents];
			unsigned empty = 0;
			if (!event.ready.compare_exchange_strong(empty, 1, std::memory_order_acquire)) {
				g_dropped.fetch_add(1, std::memory_order_relaxed);
				return EXCEPTION_CONTINUE_EXECUTION;
			}
			event.thread = GetCurrentThreadId();
			event.mask = mask;
			event.tick = GetTickCount64();
			event.target = watch->target;
			event.context = context;
			event.depth = 0;
			event.object.fill(0);
			event.payload.fill(0);
			event.code.fill(0);
			Read(event.object.data(), watch->target.object, event.object.size());
			Read(event.payload.data(), watch->slot, event.payload.size());
			DWORD64 base = 0;
			if (const auto function = RtlLookupFunctionEntry(context.Rip - 1, &base, nullptr)) {
				event.function = base + function->BeginAddress;
				event.codeSize = static_cast<std::uint32_t>(std::min<std::size_t>(function->EndAddress - function->BeginAddress, event.code.size()));
				Read(event.code.data(), event.function, event.codeSize);
			} else {
				event.function = context.Rip - 32;
				event.codeSize = 64;
				Read(event.code.data(), event.function, event.codeSize);
			}
			Unwind(event);
			event.ready.store(2, std::memory_order_release);
			return EXCEPTION_CONTINUE_EXECUTION;
		}

		void Address(std::uintptr_t a_address)
		{
			HMODULE module = nullptr;
			wchar_t path[MAX_PATH]{};
			if (GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
					reinterpret_cast<LPCWSTR>(a_address), &module) && GetModuleFileNameW(module, path, MAX_PATH)) {
				const auto name = std::wcsrchr(path, L'\\');
				std::fprintf(g_log, "%ls+0x%llX", name ? name + 1 : path, static_cast<unsigned long long>(a_address - reinterpret_cast<std::uintptr_t>(module)));
			} else {
				std::fprintf(g_log, "0x%llX", static_cast<unsigned long long>(a_address));
			}
		}

		void Drain()
		{
			for (auto& event : g_events) {
				if (event.ready.load(std::memory_order_acquire) != 2) continue;
				std::fprintf(g_log, "write tick=%llu thread=%lu mask=%lu object=0x%llX handle=0x%llX variable=%u resume=",
					event.tick, event.thread, event.mask, static_cast<unsigned long long>(event.target.object), event.target.handle, event.target.variable);
				Address(event.context.Rip);
				std::fprintf(g_log, " function="); Address(event.function);
				std::fprintf(g_log, "\nregisters rip=%llX rsp=%llX rax=%llX rbx=%llX rcx=%llX rdx=%llX rsi=%llX rdi=%llX r8=%llX r9=%llX r10=%llX r11=%llX r12=%llX r13=%llX r14=%llX r15=%llX\n",
					event.context.Rip, event.context.Rsp, event.context.Rax, event.context.Rbx, event.context.Rcx, event.context.Rdx,
					event.context.Rsi, event.context.Rdi, event.context.R8, event.context.R9, event.context.R10, event.context.R11,
					event.context.R12, event.context.R13, event.context.R14, event.context.R15);
				for (unsigned index = 0; index < 16; ++index) {
					const auto& value = event.context.FltSave.XmmRegisters[index];
					std::fprintf(g_log, "xmm%u=%016llX%016llX\n", index, static_cast<unsigned long long>(value.High), value.Low);
				}
				for (std::uint32_t index = 0; index < event.depth; ++index) {
					std::fprintf(g_log, "  #%u ", index); Address(event.frames[index]); std::fprintf(g_log, "\n");
				}
				std::fprintf(g_log, "object=");
				for (const auto byte : event.object) std::fprintf(g_log, "%02X", byte);
				std::fprintf(g_log, "\npayload=");
				for (const auto byte : event.payload) std::fprintf(g_log, "%02X", byte);
				std::fprintf(g_log, "\ncode=");
				for (std::uint32_t index = 0; index < event.codeSize; ++index) std::fprintf(g_log, "%02X", event.code[index]);
				std::fprintf(g_log, "\n");
				std::fflush(g_log);
				event.ready.store(0, std::memory_order_release);
			}
		}

		void Run()
		{
			g_worker = GetCurrentThreadId();
			std::array<Thread, 1024> threads{};
			Watch* logged = nullptr;
			for (;;) {
				Drain();
				auto watch = g_current.load(std::memory_order_acquire);
				if (watch && watch != logged) {
					std::fprintf(g_log, "arm tick=%llu object=0x%llX slot=0x%llX handle=0x%llX variable=%u\n", watch->opened,
						static_cast<unsigned long long>(watch->target.object), static_cast<unsigned long long>(watch->slot), watch->target.handle, watch->target.variable);
					std::fflush(g_log); logged = watch;
				}
				if (watch && (watch->dead.load() || GetTickCount64() - watch->opened > 15000)) {
					std::fprintf(g_log, "retire tick=%llu object=0x%llX destroyed=%u\n", GetTickCount64(),
						static_cast<unsigned long long>(watch->target.object), watch->dead.load() ? 1 : 0);
					std::fflush(g_log);
					if (g_current.compare_exchange_strong(watch, nullptr)) ++g_preferred;
					watch = g_current.load();
				}
				HANDLE snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0);
				THREADENTRY32 entry{}; entry.dwSize = sizeof(entry);
				if (snapshot != INVALID_HANDLE_VALUE && Thread32First(snapshot, &entry)) do {
					if (entry.th32OwnerProcessID != GetCurrentProcessId() || entry.th32ThreadID == g_worker) continue;
					auto saved = std::find_if(threads.begin(), threads.end(), [&](const Thread& item) { return item.handle && item.id == entry.th32ThreadID; });
					if (saved == threads.end()) {
						saved = std::find_if(threads.begin(), threads.end(), [](const Thread& item) { return !item.handle; });
						if (saved == threads.end()) continue;
						saved->handle = OpenThread(THREAD_SUSPEND_RESUME | THREAD_GET_CONTEXT | THREAD_SET_CONTEXT | SYNCHRONIZE, FALSE, entry.th32ThreadID);
						if (!saved->handle) continue;
						saved->id = entry.th32ThreadID;
					}
					if (WaitForSingleObject(saved->handle, 0) == WAIT_OBJECT_0) { CloseHandle(saved->handle); *saved = {}; continue; }
					if (saved->watch == watch) continue;
					if (SuspendThread(saved->handle) == DWORD(-1)) continue;
					CONTEXT context{}; context.ContextFlags = CONTEXT_DEBUG_REGISTERS;
					if (GetThreadContext(saved->handle, &context)) {
						bool owned = saved->watch && Matches(context, *saved->watch);
						if (!owned && (context.Dr7 & 0xFF)) {
							const auto count = std::min(g_watchCount.load(), kMaxWatches);
							for (std::size_t index = 0; index < count; ++index) if (g_watches[index].ready.load() && Matches(context, g_watches[index])) { owned = true; break; }
						}
						if (owned || !(context.Dr7 & 0xFF)) {
							if (!saved->watch && !owned) {
								saved->original[0] = context.Dr0; saved->original[1] = context.Dr1; saved->original[2] = context.Dr2;
								saved->original[3] = context.Dr3; saved->original[4] = context.Dr6; saved->original[5] = context.Dr7;
							}
							if (watch) Set(context, *watch);
							else {
								context.Dr0 = saved->original[0]; context.Dr1 = saved->original[1]; context.Dr2 = saved->original[2];
								context.Dr3 = saved->original[3]; context.Dr6 = saved->original[4]; context.Dr7 = saved->original[5];
							}
							if (SetThreadContext(saved->handle, &context)) saved->watch = watch;
						}
					}
					ResumeThread(saved->handle);
				} while (Thread32Next(snapshot, &entry));
				if (snapshot != INVALID_HANDLE_VALUE) CloseHandle(snapshot);
				std::this_thread::sleep_for(std::chrono::milliseconds(10));
			}
		}
	}

	bool Start(const std::filesystem::path& a_directory, std::uintptr_t a_gameBase)
	{
		if (g_started.exchange(true)) return true;
		g_base = a_gameBase;
		std::error_code error;
		std::filesystem::create_directories(a_directory, error);
		g_log = _wfsopen((a_directory / (L"writer-" + std::to_wstring(GetCurrentProcessId()) + L".log")).c_str(), L"w", _SH_DENYNO);
		if (!g_log) {
			g_started = false; return false;
		}
		if (!AddVectoredExceptionHandler(1, Trap)) { std::fclose(g_log); g_started = false; return false; }
		std::thread(Run).detach();
		return true;
	}

	void Offer(Target a_target, bool a_allocation) noexcept
	{
		if (!g_started.load() || g_offering.test_and_set(std::memory_order_acquire)) return;
		auto old = g_current.load();
		if (old && a_allocation && old->target.object == a_target.object) old->dead.store(true);
		if (old && !old->dead.load() && !(old->target.handle == 0 && a_target.handle != 0)) {
			g_offering.clear(std::memory_order_release); return;
		}
		const auto index = g_watchCount.fetch_add(1);
		if (index >= kMaxWatches) { g_offering.clear(std::memory_order_release); return; }
		auto& watch = g_watches[index];
		watch.target = a_target;
		watch.slot = a_target.object + layout::kObjectVariables + a_target.variable * layout::kVariableSize;
		watch.opened = GetTickCount64();
		watch.ready.store(true, std::memory_order_release);
		g_current.store(&watch, std::memory_order_release);
		g_offering.clear(std::memory_order_release);
		if (a_allocation) {
			const ULONG_PTR token = reinterpret_cast<ULONG_PTR>(&g_current);
			RaiseException(kArmException, 0, 1, &token);
		}
	}

	std::uint32_t PreferredForm() noexcept { return kForms[(g_preferred.load() + GetTickCount64() / 15000) % kForms.size()]; }
	std::uint64_t Hits() noexcept { return g_count.load(); }
	std::uint64_t Dropped() noexcept { return g_dropped.load(); }
}
