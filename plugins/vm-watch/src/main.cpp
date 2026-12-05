// VM Watch (dev only): names the script object whose variable slot is overwritten, within seconds of the
// write instead of at the next save.
//
// A save crashed in its Papyrus string-collection pass because one attached script object's variable held
// two floats where its TypeInfo belongs. Every two seconds this plugin repeats that pass's reads (Scan.h)
// over the VM's attached scripts, under the lock the save takes. A slot the save could not follow is
// logged with its script, the form or alias it is attached to, the variable and the raw bytes. A slot
// that is still wrong 100 ms later is reported to DevBench as a critical notice and the process is dumped.
//
// DevBench reaches it as `inspect kind=vmwatch` with action status (default), scan or selftest.

#include "Dump.h"
#include "Scan.h"
#include "WaterWatch.h"
#include "WriterWatch.h"
#include <SKSE/ContextHook.h>

#include <SimpleIni.h>

#include <chrono>
#include <filesystem>
#include <format>
#include <thread>
#include <vector>

namespace
{
	using namespace vmwatch;
	using VM = RE::BSScript::Internal::VirtualMachine;
	using Clock = std::chrono::steady_clock;
	using Microseconds = std::chrono::duration<double, std::micro>;

	constexpr auto          kInterval = 2s;
	constexpr auto          kConfirmDelay = 100ms;
	constexpr std::uint32_t kSliceSlots = 256;  // table slots scanned per hold of the lock
	constexpr std::uint32_t kSummaryPasses = 30;
	constexpr std::size_t   kMaxLoggedCandidates = 64;
	constexpr std::size_t   kBytesBefore = 0x40;
	constexpr std::int32_t  kMaxLoggedVariables = 128;
	constexpr double        kLongHoldUs = 500;
	constexpr std::uint64_t kDumpWindow = 0x100000;  // memory kept on each side of the object in the small dump
	constexpr std::uint64_t kFullDumpFreeBytes = 64ull << 30;
	constexpr std::uint64_t kSelfTestType = 0x3EB11CDC3F46EE02;  // the TypeInfo the crashing save read

	static_assert(offsetof(VM, attachedScriptsLock) == layout::kVMAttachedLock);
	static_assert(offsetof(VM, attachedScripts) + 0x0C == layout::kVMAttachedCapacity);
	static_assert(offsetof(VM, attachedScripts) + 0x28 == layout::kVMAttachedEntries);
	static_assert(offsetof(VM, objectsAwaitingCleanup) == layout::kVMCleanupData);
	static_assert(offsetof(VM, objectsAwaitingCleanup) + 0x10 == layout::kVMCleanupSize);
	static_assert(sizeof(RE::BSScript::Object) == layout::kObjectVariables);
	static_assert(sizeof(RE::BSScript::Variable) == layout::kVariableSize);

	// The part of DevBench's plugin C-ABI (revision 1) that the watch calls. Slots keep DevBench's order.
	namespace devbench
	{
		using WriteFn = void (*)(void* a_sink, const char* a_resultJson);
		using ToolFn = void (*)(void* a_context, const char* a_argsJson, void* a_sink, WriteFn a_write);

		struct Message
		{
			enum : std::uint32_t
			{
				kGetInterface = 0x9A3F1C08
			};
			void* (*GetApiFunction)(unsigned int a_revision) = nullptr;
		};

		struct Interface
		{
			virtual unsigned int GetBuildNumber() = 0;
			virtual bool         RegisterTool(const char* a_name, const char* a_descriptorJson, ToolFn a_handler, void* a_context) = 0;
			virtual void         EmitEvent(const char* a_topic, const char* a_payloadJson) = 0;
			virtual bool         RegisterMenuHandler(const char* a_menu, const char* a_descriptorJson, ToolFn a_handler, void* a_context) = 0;
			virtual bool         RegisterToolExtension(const char* a_baseTool, const char* a_key, const char* a_descriptorJson, ToolFn a_handler, void* a_context) = 0;  // build 10500
			virtual bool         SetTimeScale(float a_scale, std::uint32_t a_leaseMs, const char* a_owner) = 0;
			virtual float        GetTimeScale() = 0;
			virtual bool         PostNotice(const char* a_key, const char* a_source, const char* a_severity, const char* a_text, std::uint32_t a_ttlMs) = 0;  // build 13400
		};

		constexpr unsigned int kExtensionsBuild = 10500;
		constexpr unsigned int kNoticesBuild = 13400;
	}

	// What a finding pointed at, copied while the lock still pinned the object.
	struct Capture
	{
		Finding                   finding;
		std::string               script;
		std::string               variable;
		std::int32_t              variables{ -1 };
		std::vector<std::uint8_t> before;
		std::vector<std::uint8_t> bytes;
	};

	struct Pass
	{
		Tally                tally;
		Findings             findings;
		std::vector<Capture> captures;
		std::uint32_t        slices{ 0 };
		bool                 complete{ false };
		double               wallUs{ 0 };
		double               holdUs{ 0 };     // the lock holds of every slice, summed
		double               maxHoldUs{ 0 };  // the longest single hold: what another thread can wait for the lock
		double               maxWaitUs{ 0 };  // the longest this pass waited for the lock
	};

	struct Stats
	{
		std::uint64_t passes{ 0 };
		std::uint64_t partial{ 0 };
		Pass          last;
		double        sumWallUs{ 0 };
		double        sumHoldUs{ 0 };
		double        maxWallUs{ 0 };
		double        maxHoldUs{ 0 };
		double        maxWaitUs{ 0 };
		std::uint64_t slices{ 0 };
		std::uint64_t longHolds{ 0 };  // holds over kLongHoldUs: the watch thread lost its core while it held the lock
		std::uint64_t maxScripts{ 0 };
		std::uint64_t candidates{ 0 };
		std::uint64_t transient{ 0 };
		std::uint64_t confirmed{ 0 };
	};

	std::mutex                 g_mutex;  // one pass at a time; guards everything below
	TypeCache                  g_types;
	Stats                      g_stats;
	std::vector<Finding>       g_reported;
	std::size_t                g_loggedCandidates = 0;
	std::vector<std::string>   g_dumps;
	std::filesystem::path      g_dumpDirectory;
	devbench::Interface*       g_devbench = nullptr;
	unsigned int               g_devbenchBuild = 0;
	std::atomic<bool>          g_watching = false;

	std::string Stamp(const char* a_format)
	{
		const auto now = std::chrono::floor<std::chrono::milliseconds>(std::chrono::system_clock::now());
		return std::vformat(a_format, std::make_format_args(now));
	}

	std::string Quote(std::string_view a_text)
	{
		std::string out = "\"";
		for (const char c : a_text) {
			if (c == '"' || c == '\\') {
				out += '\\';
				out += c;
			} else if (static_cast<unsigned char>(c) < 0x20) {
				out += std::format("\\u{:04x}", static_cast<unsigned>(c));
			} else {
				out += c;
			}
		}
		return out + '"';
	}

	std::string Hex(const std::vector<std::uint8_t>& a_bytes, std::size_t a_from, std::size_t a_count)
	{
		std::string out;
		for (auto index = a_from; index < a_from + a_count && index < a_bytes.size(); ++index) {
			out += std::format("{:02X}{}", a_bytes[index], index % 8 == 7 ? " " : "");
		}
		return out;
	}

	std::string SafeString(std::uintptr_t a_text)
	{
		std::string out;
		char        c = 0;
		while (out.size() < 127 && a_text != 0 && SafeCopy(&c, a_text + out.size(), 1) && c != 0) {
			out += c;
		}
		return out;
	}

	// The name of variable a_index of an object of a_type. Indexes run through the root type's variables
	// first and the object's own type's last.
	const char* VariableName(const RE::BSScript::ObjectTypeInfo* a_type, std::uint32_t a_index) noexcept
	{
		__try {
			const RE::BSScript::ObjectTypeInfo* chain[64];
			int                                 depth = 0;
			for (auto type = a_type; type && depth < 64; type = type->GetParent()) {
				chain[depth++] = type;
			}
			while (depth-- > 0) {
				const auto count = chain[depth]->GetNumVariables();
				if (a_index < count) {
					return chain[depth]->GetVariableIter()[a_index].name.c_str();
				}
				a_index -= count;
			}
		} __except (1) {
		}
		return nullptr;
	}

	Capture MakeCapture(const Finding& a_finding)
	{
		Capture capture{ a_finding };
		const bool objectReadable = a_finding.fault != Fault::kUnreadable;
		std::uintptr_t type = 0;
		if (objectReadable && a_finding.fault != Fault::kObjectType && SafeCopy(&type, a_finding.object + layout::kObjectType, sizeof(type))) {
			capture.variables = g_types.Variables(type);
			std::uintptr_t name = 0;
			if (SafeCopy(&name, type + layout::kTypeName, sizeof(name))) {
				capture.script = SafeString(name);
			}
			if (a_finding.variable != kHeader) {
				capture.variable = SafeString(reinterpret_cast<std::uintptr_t>(
					VariableName(reinterpret_cast<const RE::BSScript::ObjectTypeInfo*>(type), a_finding.variable)));
			}
		}
		capture.before.resize(kBytesBefore);
		if (!SafeCopy(capture.before.data(), a_finding.object - kBytesBefore, kBytesBefore)) {
			capture.before.clear();
		}
		capture.bytes.resize(layout::kObjectVariables + std::clamp(capture.variables, 8, kMaxLoggedVariables) * layout::kVariableSize);
		while (!capture.bytes.empty() && !SafeCopy(capture.bytes.data(), a_finding.object, capture.bytes.size())) {
			capture.bytes.resize(capture.bytes.size() / 2);
		}
		return capture;
	}

	// One walk of the table. The lock is released after every kSliceSlots slots so that no thread waits
	// behind a whole pass; a table that is rebuilt between slices ends the pass early.
	Pass RunPass(VM* a_vm)
	{
		const auto base = reinterpret_cast<std::uintptr_t>(a_vm);
		Pass       pass;
		g_types.Clear();
		std::uintptr_t entries = 0;
		std::uint32_t  capacity = 0;
		std::uint32_t  next = 0;
		bool           same = true;
		const auto     started = Clock::now();
		while (same && !pass.complete) {
			const auto asked = Clock::now();
			a_vm->attachedScriptsLock.Lock();
			const auto locked = Clock::now();
			const auto nowEntries = detail::Read<std::uintptr_t>(base + layout::kVMAttachedEntries);
			const auto nowCapacity = nowEntries != 0 ? detail::Read<std::uint32_t>(base + layout::kVMAttachedCapacity) : 0;
			if (pass.slices == 0) {
				entries = nowEntries;
				capacity = nowCapacity;
			}
			same = nowEntries == entries && nowCapacity == capacity;
			if (same) {
				const auto found = pass.findings.count;
				const auto end = std::min(next + kSliceSlots, capacity);
				ScanEntries(entries, next, end, g_types, pass.tally, pass.findings);
				next = end;
				if (next == capacity) {
					ScanCleanupList(detail::Read<std::uintptr_t>(base + layout::kVMCleanupData), detail::Read<std::uint32_t>(base + layout::kVMCleanupSize),
						g_types, pass.tally, pass.findings);
					pass.complete = true;
				}
				for (auto index = found; index < pass.findings.count; ++index) {
					pass.captures.push_back(MakeCapture(pass.findings.items[index]));
				}
			}
			const auto hold = Microseconds(Clock::now() - locked).count();
			a_vm->attachedScriptsLock.Unlock();
			++pass.slices;
			++g_stats.slices;
			g_stats.longHolds += hold > kLongHoldUs ? 1 : 0;
			pass.holdUs += hold;
			pass.maxHoldUs = std::max(pass.maxHoldUs, hold);
			pass.maxWaitUs = std::max(pass.maxWaitUs, Microseconds(locked - asked).count());
			for (int spin = 0; spin < 32; ++spin) {  // leave a gap a spinning waiter can take the lock in
				_mm_pause();
			}
		}
		pass.wallUs = Microseconds(Clock::now() - started).count();

		++g_stats.passes;
		g_stats.partial += pass.complete ? 0 : 1;
		g_stats.sumWallUs += pass.wallUs;
		g_stats.sumHoldUs += pass.holdUs;
		g_stats.maxWallUs = std::max(g_stats.maxWallUs, pass.wallUs);
		g_stats.maxHoldUs = std::max(g_stats.maxHoldUs, pass.maxHoldUs);
		g_stats.maxWaitUs = std::max(g_stats.maxWaitUs, pass.maxWaitUs);
		g_stats.maxScripts = std::max(g_stats.maxScripts, pass.tally.scripts);
		g_stats.last = pass;
		return pass;
	}

	std::string Attached(VM* a_vm, std::uint64_t a_handle)
	{
		if (a_handle == 0) {
			return "(awaiting cleanup)";
		}
		RE::BSFixedString text;
		a_vm->handlePolicy->ConvertHandleToString(a_handle, text);
		return text.c_str();
	}

	std::string Describe(VM* a_vm, const Capture& a_capture)
	{
		const auto& finding = a_capture.finding;
		float       floats[2];
		std::memcpy(floats, &finding.type, sizeof(floats));
		const auto slot = finding.variable == kHeader ? finding.object : finding.object + layout::kObjectVariables + finding.variable * layout::kVariableSize;
		return std::format("fault={} script={} variable={} of {} ({}) attached=\"{}\" handle={:#018x} object={:#x} slot={:#x} type={:#018x} value={:#018x} (type word as floats {:g} {:g})",
			Name(finding.fault), a_capture.script.empty() ? "?" : a_capture.script,
			finding.variable == kHeader ? "header" : std::to_string(finding.variable), a_capture.variables,
			a_capture.variable.empty() ? "?" : a_capture.variable, Attached(a_vm, finding.handle), finding.handle, finding.object, slot,
			finding.type, finding.value, floats[0], floats[1]);
	}

	void LogCapture(const char* a_kind, const std::string& a_description, const Capture& a_capture)
	{
		logger::critical("{} {} {}", a_kind, Stamp("{:%FT%T}Z"), a_description);
		if (!a_capture.before.empty()) {
			logger::critical("  object-{:#04x}: {}", kBytesBefore, Hex(a_capture.before, 0, a_capture.before.size()));
		}
		for (std::size_t offset = 0; offset < a_capture.bytes.size(); offset += 32) {
			logger::critical("  object+{:#06x}: {}", offset, Hex(a_capture.bytes, offset, 32));
		}
		spdlog::default_logger()->flush();
	}

	// Writes a dump into the dump directory and returns its path, or an empty string. A window of 0 is a full dump.
	std::string WriteDump(std::string_view a_tag, std::uintptr_t a_focus, std::uint64_t a_window)
	{
		std::error_code error;
		std::filesystem::create_directories(g_dumpDirectory, error);
		const auto path = g_dumpDirectory / std::format("vmwatch-{}-{}.dmp", Stamp("{:%Y%m%dT%H%M%S}"), a_tag);
		const auto result = WriteProcessDump(path, a_focus, a_window);
		if (!result.ok) {
			logger::error("dump: {} failed (error {:#x})", path.string(), result.error);
			return {};
		}
		logger::critical("dump: wrote {} ({} bytes, {:.0f} ms)", path.string(), result.bytes, result.milliseconds);
		spdlog::default_logger()->flush();
		g_dumps.push_back(path.string());
		return path.string();
	}

	void Notify(const char* a_key, const char* a_severity, const std::string& a_text, std::uint32_t a_ttlMs)
	{
		if (g_devbench && g_devbenchBuild >= devbench::kNoticesBuild) {
			g_devbench->PostNotice(a_key, "ElderSoulsVMWatch", a_severity, a_text.c_str(), a_ttlMs);
		}
	}

	bool Reported(const Finding& a_finding)
	{
		return std::ranges::find(g_reported, a_finding) != g_reported.end();
	}

	// A pass, and a second one after kConfirmDelay when the first finds a slot that was not reported
	// before. Every such slot is logged at once as a candidate. One that the second pass reads with the
	// same bytes is confirmed; the others were variables caught mid-assignment and are logged as transient.
	// Returns the number of slots confirmed.
	std::uint32_t Cycle(VM* a_vm)
	{
		auto first = RunPass(a_vm);
		std::erase_if(first.captures, [](const Capture& a_capture) { return Reported(a_capture.finding); });
		if (first.captures.empty()) {
			return 0;
		}
		g_stats.candidates += first.captures.size();
		for (const auto& capture : first.captures) {
			if (g_loggedCandidates < kMaxLoggedCandidates) {
				++g_loggedCandidates;
				LogCapture("candidate", Describe(a_vm, capture), capture);
			}
		}
		std::this_thread::sleep_for(kConfirmDelay);
		const auto    second = RunPass(a_vm);
		std::uint32_t confirmed = 0;
		for (const auto& capture : first.captures) {
			const auto again = std::ranges::find(second.captures, capture.finding, &Capture::finding);
			if (again == second.captures.end()) {
				++g_stats.transient;
				logger::warn("transient {} object={:#x} variable={} type={:#018x} value={:#018x}", Stamp("{:%FT%T}Z"), capture.finding.object,
					capture.finding.variable, capture.finding.type, capture.finding.value);
				continue;
			}
			++confirmed;
			++g_stats.confirmed;
			g_reported.push_back(capture.finding);
			const auto description = Describe(a_vm, *again);
			LogCapture("CONFIRMED", description, *again);
			Notify("vmwatch", "critical", "Papyrus variable slot overwritten: " + description, 0);
			if (g_stats.confirmed == 1) {
				WriteDump("hit", capture.finding.object, kDumpWindow);
				ULARGE_INTEGER free{};
				if (GetDiskFreeSpaceExW(g_dumpDirectory.c_str(), &free, nullptr, nullptr) && free.QuadPart >= kFullDumpFreeBytes) {
					WriteDump("hit-full", capture.finding.object, 0);
				}
			}
		}
		return confirmed;
	}

	std::string PassJson(const Pass& a_pass)
	{
		return std::format(R"({{"scripts":{},"variables":{},"slices":{},"complete":{},"wallUs":{:.0f},"holdUs":{:.0f},"maxHoldUs":{:.1f},"maxWaitUs":{:.1f},"findings":{}}})",
			a_pass.tally.scripts, a_pass.tally.variables, a_pass.slices, a_pass.complete, a_pass.wallUs, a_pass.holdUs, a_pass.maxHoldUs, a_pass.maxWaitUs,
			a_pass.findings.count + a_pass.findings.dropped);
	}

	std::string StatusJson()
	{
		std::string dumps;
		for (const auto& dump : g_dumps) {
			dumps += (dumps.empty() ? "" : ",") + Quote(dump);
		}
		const auto passes = static_cast<double>(std::max<std::uint64_t>(g_stats.passes, 1));
		return std::format(
			R"("watching":{},"intervalMs":{},"sliceSlots":{},"passes":{},"partial":{},"last":{},"meanWallUs":{:.0f},"meanHoldUs":{:.0f},"maxWallUs":{:.0f},"maxHoldUs":{:.1f},"maxWaitUs":{:.1f},"slices":{},"holdsOver{:.0f}Us":{},"maxScripts":{},"candidates":{},"transient":{},"confirmed":{},"dumps":[{}],"dumpDirectory":{})",
			g_watching.load(), std::chrono::milliseconds(kInterval).count(), kSliceSlots, g_stats.passes, g_stats.partial, PassJson(g_stats.last),
			g_stats.sumWallUs / passes, g_stats.sumHoldUs / passes, g_stats.maxWallUs, g_stats.maxHoldUs, g_stats.maxWaitUs, g_stats.slices, kLongHoldUs,
			g_stats.longHolds, g_stats.maxScripts, g_stats.candidates, g_stats.transient, g_stats.confirmed, dumps, Quote(g_dumpDirectory.string())) +
			std::format(R"(,"writerHits":{},"writerDropped":{},"writerPreferred":"{:08X}",{})", writer::Hits(), writer::Dropped(), writer::PreferredForm(),
				water::StatusJson());
	}

	// Proves the walk, detection, report, notice and dump path on real data without touching the VM: checks
	// that the walk's occupied slots are the table's own element count, copies one live object, plants the
	// crash's TypeInfo in the copy and runs the scan on the copy.
	std::string SelfTest(VM* a_vm)
	{
		std::uint64_t              handle = 0;
		std::uintptr_t             original = 0;
		std::uint32_t              variables = 0;
		std::vector<std::uint64_t> buffer;
		std::uint32_t              tableHandles = 0;
		std::uint32_t              walkedHandles = 0;
		{
			RE::BSSpinLockGuard guard(a_vm->attachedScriptsLock);
			const auto          base = reinterpret_cast<std::uintptr_t>(a_vm);
			const auto          entries = detail::Read<std::uintptr_t>(base + layout::kVMAttachedEntries);
			const auto          capacity = entries != 0 ? detail::Read<std::uint32_t>(base + layout::kVMAttachedCapacity) : 0;
			g_types.Clear();
			tableHandles = a_vm->attachedScripts.size();
			for (std::uint32_t index = 0; index < capacity; ++index) {
				std::uint64_t entry[4];
				std::uint64_t header[2];
				if (!SafeCopy(entry, entries + index * layout::kEntrySize, sizeof(entry)) || entry[3] == 0) {
					continue;
				}
				++walkedHandles;
				if (original != 0 || static_cast<std::uint32_t>(entry[1]) != 1) {
					continue;
				}
				const auto object = entry[2] & ~std::uint64_t{ 1 };
				if (object == 0 || !SafeCopy(header, object, sizeof(header)) || (header[0] & 1) == 0 || !IsFollowed(header[1]) || ClassifyType(header[1]) != Fault::kNone) {
					continue;
				}
				const auto count = g_types.Variables(header[1]);
				if (count < 2 || count > 256) {
					continue;
				}
				buffer.resize((kBytesBefore + layout::kObjectVariables + count * layout::kVariableSize) / sizeof(std::uint64_t));
				if (SafeCopy(buffer.data(), object - kBytesBefore, buffer.size() * sizeof(std::uint64_t))) {
					handle = entry[0];
					original = object;
					variables = static_cast<std::uint32_t>(count);
				}
			}
		}
		if (original == 0) {
			return R"("selftest":"skipped","reason":"no constructed script object with two or more variables is attached yet; load a save first")";
		}
		const auto    copy = reinterpret_cast<std::uintptr_t>(buffer.data()) + kBytesBefore;
		const auto    planted = variables / 2;
		const std::uint64_t entry[4]{ handle, 1, copy, 1 };
		const auto          scan = [&] {
			Tally    tally;
			Findings out;
			g_types.Clear();
			ScanEntries(reinterpret_cast<std::uintptr_t>(entry), 0, 1, g_types, tally, out);
			return std::pair{ tally, out };
		};
		const auto [cleanTally, clean] = scan();
		const auto slot = (kBytesBefore + layout::kObjectVariables + planted * layout::kVariableSize) / sizeof(std::uint64_t);
		const auto value = buffer[slot + 1];
		buffer[slot] = kSelfTestType;
		const auto [tally, found] = scan();
		const Finding expected{ handle, copy, planted, Fault::kTypeNotPointer, kSelfTestType, value };
		const bool pass = walkedHandles == tableHandles && clean.count == 0 && cleanTally.variables == variables && found.count == 1 && found.items[0] == expected;
		std::string description = "no finding";
		std::string dump;
		if (found.count != 0) {
			const auto capture = MakeCapture(found.items[0]);
			description = Describe(a_vm, capture);
			LogCapture("selftest", std::format("(a copy of object {:#x}) {}", original, description), capture);
			Notify("vmwatch-selftest", "info", "VM Watch self-test: " + description, 15000);
			dump = WriteDump("selftest", original, kDumpWindow);
		}
		std::error_code error;
		return std::format(R"("selftest":{},"tableHandles":{},"walkedHandles":{},"cleanCopyFindings":{},"variables":{},"planted":{},"description":{},"dump":{},"dumpBytes":{})",
			Quote(pass ? "pass" : "fail"), tableHandles, walkedHandles, clean.count, variables, planted, Quote(description), Quote(dump),
			dump.empty() ? 0 : std::filesystem::file_size(dump, error));
	}

	void Tool(void*, const char* a_argsJson, void* a_sink, devbench::WriteFn a_write)
	{
		std::string reply;
		try {
			const std::string_view args = a_argsJson ? a_argsJson : "";
			const auto             vm = VM::GetSingleton();
			std::scoped_lock       guard(g_mutex);
			if (!g_watching || !vm) {
				reply = R"({"watching":false})";
			} else if (args.contains(R"("action":"scan")")) {
				const auto confirmed = Cycle(vm);
				reply = std::format(R"({{"scanConfirmed":{},{}}})", confirmed, StatusJson());
			} else if (args.contains(R"("action":"waterselftest")")) {
				reply = std::format("{{{},{}}}", water::SelfTest(), StatusJson());
			} else if (args.contains(R"("action":"selftest")")) {
				reply = std::format("{{{},{}}}", SelfTest(vm), StatusJson());
			} else {
				reply = std::format("{{{}}}", StatusJson());
			}
		} catch (const std::exception& error) {
			reply = std::format(R"({{"error":{}}})", Quote(error.what()));
		}
		a_write(a_sink, reply.c_str());
	}

	void Watch()
	{
		const auto vm = VM::GetSingleton();
		bool       staleWaterNoticed = false;
		for (;;) {
			std::this_thread::sleep_for(kInterval);
			if (RE::Main::GetSingleton()->quitGame) {
				g_watching = false;
				return;
			}
			std::scoped_lock guard(g_mutex);
			Cycle(vm);
			if (!staleWaterNoticed && water::StaleWrites() != 0) {
				staleWaterNoticed = true;
				Notify("vmwatch-water", "critical", "TESWaterNormals wrote scroll offsets through a pointer to a freed water material; see ElderSoulsVMWatch.log", 0);
			}
			if (g_stats.passes % kSummaryPasses == 0) {
				logger::info("status {{{}}}", StatusJson());
			}
		}
	}

	void WatchAllocation(CONTEXT& a_context)
	{
		const auto object = static_cast<std::uintptr_t>(a_context.Rdi);
		std::uintptr_t type = 0;
		std::uintptr_t name = 0;
		char text[128]{};
		if (!SafeCopy(&type, object + layout::kObjectType, sizeof(type)) ||
		    !SafeCopy(&name, type + layout::kTypeName, sizeof(name)) ||
		    !SafeCopy(text, name, sizeof(text) - 1)) return;
		if (_stricmp(text, "traptriggerbase") == 0) writer::Offer({ object, 0, 13 }, true);
		else if (_stricmp(text, "TrapFlamethrower") == 0) writer::Offer({ object, 0, 77 }, true);
	}

	void SelectWriterTargets()
	{
		const auto vm = VM::GetSingleton();
		while (!RE::Main::GetSingleton()->quitGame) {
			{
				RE::BSSpinLockGuard guard(vm->attachedScriptsLock);
				const auto handle = std::uint64_t{ 0x0000FFFF00000000 } | writer::PreferredForm();
				const auto entry = vm->attachedScripts.find(handle);
				if (entry != vm->attachedScripts.end()) {
					for (const auto& script : entry->second) {
						std::uintptr_t object = 0;
						std::memcpy(&object, &script, sizeof(object));
						object &= ~std::uintptr_t{ 1 };
						std::uintptr_t type = 0;
						std::uintptr_t name = 0;
						std::uint32_t flags = 0;
						char text[128]{};
						if (!SafeCopy(&flags, object, sizeof(flags)) || !(flags & 1) ||
						    !SafeCopy(&type, object + layout::kObjectType, sizeof(type)) ||
						    !SafeCopy(&name, type + layout::kTypeName, sizeof(name)) ||
						    !SafeCopy(text, name, sizeof(text) - 1)) continue;
						const auto variable = _stricmp(text, "traptriggerbase") == 0 ? 13u :
						                      _stricmp(text, "TrapFlamethrower") == 0 ? 77u : kHeader;
						if (variable != kHeader) writer::Offer({ object, handle, variable });
					}
				}
			}
			std::this_thread::sleep_for(10ms);
		}
	}

	void Start()
	{
		if (REL::Module::get().version() != SKSE::RUNTIME_SSE_1_6_1170) {
			logger::warn("The watch reads VM offsets taken from 1.6.1170; this runtime is {}. Not watching.", REL::Module::get().version().string());
			return;
		}
		CSimpleIniA ini;
		ini.LoadFile("Data/SKSE/Plugins/ElderSoulsVMWatch.ini");
		g_dumpDirectory = ini.GetValue("Watch", "DumpDirectory", "");
		if (g_dumpDirectory.empty()) {
			g_dumpDirectory = SKSE::log::log_directory().value_or(std::filesystem::temp_directory_path());
		}

		const bool writerBreakpoints = ini.GetBoolValue("Watch", "WriterBreakpoints", false);
		const bool waterWatch = ini.GetBoolValue("Watch", "WaterWatch", false);
		if (writerBreakpoints || waterWatch) {
			SKSE::AllocTrampoline(640);  // one allocation: the constructor hook's 512 bytes and the water watch's five calls
		}
		if (writerBreakpoints) {
			const REL::Relocation<std::uintptr_t> constructor{ RELOCATION_ID(97471, 104255) };
			const std::uint8_t expected[]{ 0x48, 0x8B, 0xC7, 0x48, 0x8B, 0x5C, 0x24, 0x50 };
			if (std::memcmp(reinterpret_cast<void*>(constructor.address() + 0x79), expected, sizeof(expected)) == 0 &&
			    writer::Start(g_dumpDirectory, REL::Module::get().base())) {
				if (SKSE::stl::install_context_hook(constructor.address() + 0x79, 8, WatchAllocation, -8)) {
					std::thread(SelectWriterTargets).detach();
					logger::info("Writer breakpoints enabled: complete 24-byte range, header lifetime watch, 10 ms thread enrollment.");
				} else {
					logger::error("Writer constructor hook failed.");
				}
			} else {
				logger::error("Writer breakpoints refused: constructor bytes or output initialization failed.");
			}
		}
		if (waterWatch && water::Install()) {
			logger::info("Water watch enabled: water material lifetimes and both TESWaterNormals::Update calls.");
		}

		devbench::Message message;
		SKSE::GetMessagingInterface()->Dispatch(devbench::Message::kGetInterface, &message, sizeof(devbench::Message*), "devbench");
		if (message.GetApiFunction) {
			g_devbench = static_cast<devbench::Interface*>(message.GetApiFunction(1));
		}
		if (g_devbench) {
			g_devbenchBuild = g_devbench->GetBuildNumber();
			if (g_devbenchBuild >= devbench::kExtensionsBuild) {
				g_devbench->RegisterToolExtension("inspect", "vmwatch",
					R"({"description":"Elder Souls VM Watch: validates every attached Papyrus script variable as the save's string pass reads it. action=status (default) returns pass counts, cost and hits; action=scan runs a pass now; action=selftest proves detection, report and dump on a copy of a live object; action=waterselftest frees a real water material under a stand-in holder and must report the next update."})",
					Tool, nullptr);
			}
		}
		g_watching = true;
		std::thread(Watch).detach();
		logger::info("Watching attached scripts every {} s, {} table slots per lock hold; dumps go to {}; DevBench build {}.",
			kInterval.count(), kSliceSlots, g_dumpDirectory.string(), g_devbenchBuild);
	}
}

SKSEPluginLoad(const SKSE::LoadInterface* a_skse)
{
	SKSE::Init(a_skse);
	spdlog::flush_on(spdlog::level::info);
	SKSE::GetMessagingInterface()->RegisterListener([](SKSE::MessagingInterface::Message* a_message) {
		if (a_message->type == SKSE::MessagingInterface::kDataLoaded) {
			Start();
		}
	});
	return true;
}
