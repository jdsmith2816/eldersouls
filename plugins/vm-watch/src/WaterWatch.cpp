// Water Watch (dev only): names the free that leaves TESWaterNormals writing into memory it does not own.
//
// The six floats that overwrote Papyrus variables and Havok data are BSWaterShaderMaterial's three normal
// scroll offsets (+0x100, 24 bytes of a 0x180-byte object). TESWaterNormals::Update (1.6.1170 ID 32170)
// writes them every frame through TESWaterNormals::waterMaterial, a plain pointer to the material of the
// first water object of that water type. This watch records every water material's creation and
// destruction, and before each update asks whether the pointer still names the allocation it first named.
// A stale update is logged with the free's stack, the bytes at the address before and after the game's
// write, and the water objects that keep the TESWaterNormals alive. It changes nothing the game does.

#include "WaterWatch.h"

#include "Scan.h"
#include "WaterTrack.h"
#include "WaterHookTarget.h"

#include <bit>
#include <format>
#include <set>
#include <tuple>

namespace vmwatch::water
{
	namespace
	{
		constexpr std::size_t kScroll = offsetof(RE::BSWaterShaderMaterial, normalScroll1);
		constexpr std::size_t kScrollEnd = offsetof(RE::BSWaterShaderMaterial, uvScaleA);  // the update rewrites up to here
		static_assert(sizeof(RE::BSWaterShaderMaterial) == 0x180);
		static_assert(kScroll == 0x100 && kScrollEnd == 0x120);
		static_assert(offsetof(RE::TESWaterNormals, waterMaterial) == 0x28);
		static_assert(offsetof(RE::TESWaterObject, normals) == 0x50);

		using Update = void(RE::TESWaterNormals*);
		using Create = RE::BSShaderMaterial*(RE::BSShaderMaterial*);
		using Delete = void*(void*, std::uint32_t);
		using Disable = void(RE::TESWaterSystem*, bool, bool);
		using Remove = bool(RE::TESWaterSystem*, RE::NiAVObject*);

		struct Site
		{
			REL::ID       function;
			std::ptrdiff_t offset;
			const char*   name;
		};

		// Both calls of TESWaterNormals::Update.
		const std::array kSites{
			Site{ REL::ID(32179), 0xA04, "TESWaterSystem::AddWater" },  // es-audit: ae-only 32179+0xA04 calls 32170
			Site{ REL::ID(32174), 0xCFE, "TESWaterSystem::Update" },    // es-audit: ae-only 32174+0xCFE calls 32170
		};

		// Both calls of TESWaterSystem::RemoveWater.
		const std::array kRemoveSites{
			Site{ REL::ID(32210), 0x10, "TESWaterSystem::RemoveLODWater" },  // es-audit: ae-only 32210+0x10 calls 32182
			Site{ REL::ID(32230), 0x39, "cell water removal" },              // es-audit: ae-only 32230+0x39 calls 32182
		};

		Tracker&                   g_tracker = *new Tracker;  // never destroyed: the hooks outlive this DLL's statics at process exit
		std::array<Update*, 2>      g_update{};
		Update*                    g_engineUpdate = nullptr;
		Create*                    g_create = nullptr;
		Delete*                    g_deleteMaterial = nullptr;
		Delete*                    g_deleteNormals = nullptr;
		Disable*                   g_disable = nullptr;
		Remove*                    g_remove = nullptr;
		Delete*                    g_deleteObject = nullptr;
		std::atomic<std::uint64_t> g_leftover = 0;
		std::atomic<std::uint64_t> g_orphaned = 0;
		std::atomic<std::uint64_t> g_reflections = 0;
		std::atomic<std::uint64_t> g_selfTests = 0;
		std::atomic<std::uint64_t> g_diverged = 0;
		thread_local bool          g_selfTest = false;

		// The water clock: TESWaterNormals::Update multiplies each wind speed by it, so a scroll offset found in
		// a victim gives the clock value of the last stale write (0.008 per clock unit on the first channel of
		// the list's default water). Every water line carries it to place that write in the session.
		const double* g_clock = nullptr;

		double Clock() noexcept
		{
			return g_clock ? *g_clock : -1.0;
		}

		std::string Where(const void* a_address)
		{
			HMODULE module = nullptr;
			wchar_t path[MAX_PATH]{};
			if (GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, static_cast<LPCWSTR>(a_address), &module) &&
				GetModuleFileNameW(module, path, MAX_PATH)) {
				return std::format("{}+{:#X}", std::filesystem::path(path).filename().string(),
					reinterpret_cast<std::uintptr_t>(a_address) - reinterpret_cast<std::uintptr_t>(module));
			}
			return std::format("{:#X}", reinterpret_cast<std::uintptr_t>(a_address));
		}

		void LogStack(const char* a_title, const Stack& a_stack)
		{
			logger::critical("  {} (thread {}, tick {}):", a_title, a_stack.thread, a_stack.tick);
			for (std::uint16_t index = 0; index < a_stack.depth; ++index) {
				logger::critical("    #{} {}", index, Where(a_stack.frames[index]));
			}
		}

		// The callers of a hooked function, innermost first, on one line.
		std::string Callers(const Stack& a_stack, std::uint16_t a_from, std::uint16_t a_count)
		{
			std::string out;
			for (auto index = a_from; index < a_stack.depth && index < a_from + a_count; ++index) {
				out += (out.empty() ? "" : " < ") + Where(a_stack.frames[index]);
			}
			return out;
		}

		template <std::size_t N>
		std::string Hex(const std::array<std::uint8_t, N>& a_bytes, std::size_t a_from, std::size_t a_count)
		{
			std::string out;
			for (auto index = a_from; index < a_from + a_count && index < N; ++index) {
				out += std::format("{:02X}{}", a_bytes[index], index % 8 == 7 ? " " : "");
			}
			return out;
		}

		const char* Name(State a_state)
		{
			switch (a_state) {
			case State::kLive:
				return "live";
			case State::kUntracked:
				return "untracked";
			case State::kFreed:
				return "freed";
			default:
				return "replaced";
			}
		}

		std::uint32_t FormOf(const RE::TESWaterNormals* a_normals)
		{
			return a_normals->waterType ? a_normals->waterType->GetFormID() : 0;
		}

		std::uint32_t RefsOf(std::uintptr_t a_material)
		{
			std::uint32_t refs = 0;
			SafeCopy(&refs, a_material + 8, sizeof(refs));
			return refs;
		}

		void LogBlock(const char* a_title, std::uintptr_t a_address)
		{
			std::array<std::uint8_t, sizeof(RE::BSWaterShaderMaterial)> block{};
			if (!SafeCopy(block.data(), a_address, block.size())) {
				logger::critical("  {} {:#x}: unreadable", a_title, a_address);
				return;
			}
			for (std::size_t offset = 0; offset < block.size(); offset += 32) {
				logger::critical("  {}+{:#05x}: {}", a_title, offset, Hex(block, offset, 32));
			}
		}

		// A water object that shares a TESWaterNormals, with the material its own shape draws with.
		struct Sharer
		{
			const RE::TESWaterObject* object;
			const RE::BSTriShape*     shape;
			RE::BSShaderProperty*     property;
			std::uintptr_t            material;

			std::string Describe() const
			{
				const auto owner = shape ? shape->GetUserData() : nullptr;
				return std::format("waterObject={:#x} flags={:#04x} shape={:#x} \"{}\" owner={:08X} propertyFlags={:#x} controllers={:#x} material={:#x} materialRefs={}",
					reinterpret_cast<std::uintptr_t>(object), object->flags, reinterpret_cast<std::uintptr_t>(shape), shape ? shape->name.c_str() : "",
					owner ? owner->GetFormID() : 0, property ? property->flags.underlying() : 0,
					reinterpret_cast<std::uintptr_t>(property ? property->controllers.get() : nullptr), material, material ? RefsOf(material) : 0);
			}
		};

		// Both hooked calls run under the water system's lock, which guards the array of water objects.
		template <class F>
		void ForEachSharer(const RE::TESWaterNormals* a_normals, F&& a_visit)
		{
			const auto system = RE::TESWaterSystem::GetSingleton();
			if (!system || g_selfTest) {
				return;
			}
			for (const auto& object : system->waterObjects) {
				if (!object || object->normals.get() != a_normals) {
					continue;
				}
				const auto shape = object->shape.get();
				const auto property = shape ? shape->GetGeometryRuntimeData().shaderProperty.get() : nullptr;
				a_visit(Sharer{ object.get(), shape, property, reinterpret_cast<std::uintptr_t>(property ? property->material : nullptr) });
			}
		}

		void LogSharers(const RE::TESWaterNormals* a_normals)
		{
			ForEachSharer(a_normals, [](const Sharer& a_sharer) { logger::critical("  shares it: {}", a_sharer.Describe()); });
		}

		// Water objects of one water type are meant to draw with one cached material, which lives as long as
		// any of them. One that draws with another material does not keep the TESWaterNormals' material
		// alive. Each such pair is logged once, with both materials while both can still be read.
		void LogDiverged(const RE::TESWaterNormals* a_normals, std::uintptr_t a_material, State a_state)
		{
			constexpr std::size_t kMaxLogged = 64;
			static auto& logged = *new std::set<std::tuple<std::uintptr_t, std::uintptr_t, std::uintptr_t>>;  // guarded by the water system's lock
			const auto normals = reinterpret_cast<std::uintptr_t>(a_normals);
			ForEachSharer(a_normals, [&](const Sharer& a_sharer) {
				if (a_sharer.material == a_material || logged.size() >= kMaxLogged ||
					!logged.emplace(normals, reinterpret_cast<std::uintptr_t>(a_sharer.object), a_sharer.material).second) {
					return;
				}
				++g_diverged;
				logger::critical("water DIVERGED clock={:.4f}: TESWaterNormals {:#x} (form {:08X}, refs {}) writes material {:#x} ({}, refs {}); a water object that shares it draws with another: {}",
					Clock(), normals, FormOf(a_normals), a_normals->GetRefCount(), a_material, Name(a_state), RefsOf(a_material), a_sharer.Describe());
				LogBlock("normals' material", a_material);
				LogBlock("object's material", a_sharer.material);
				spdlog::default_logger()->flush();
			});
		}

		// TESWaterReflections::waterMaterial (+0x40) is the sibling of the pointer above: plain, never released,
		// and read by AddWater when it reuses a registered TESWaterReflections. One that points at a freed
		// material is logged once, with the water objects that use it. Runs under the water system's lock.
		void LogReflections()
		{
			static auto& logged = *new std::set<std::pair<std::uintptr_t, std::uintptr_t>>;
			const auto                                                 system = RE::TESWaterSystem::GetSingleton();
			for (const auto& reflections : system->waterReflections) {
				const auto material = reinterpret_cast<std::uintptr_t>(reflections->waterMaterial);
				Stack      freed;
				if (!g_tracker.WasFreed(material, freed) || logged.size() >= 256 || !logged.emplace(reinterpret_cast<std::uintptr_t>(reflections.get()), material).second) {
					continue;
				}
				++g_reflections;
				std::uint32_t users = 0;
				for (const auto& object : system->waterObjects) {
					users += object->reflections.get() == reflections.get() ? 1 : 0;
				}
				logger::critical("water REFLECTIONS DANGLING: clock={:.4f} TESWaterReflections {:#x} (refs {}, flags {:#x}, used by {} water objects) points at freed material {:#x}, freed {} ms ago",
					Clock(), reinterpret_cast<std::uintptr_t>(reflections.get()), reflections->GetRefCount(), reflections->flags.underlying(), users, material,
					GetTickCount64() - freed.tick);
				LogStack("freed by", freed);
				spdlog::default_logger()->flush();
			}
		}

		void OnUpdate(RE::TESWaterNormals* a_normals, const char* a_site, Update* a_update)
		{
			const auto normals = reinterpret_cast<std::uintptr_t>(a_normals);
			const auto material = reinterpret_cast<std::uintptr_t>(a_normals->waterMaterial);
			const auto verdict = g_tracker.Update(normals, material);
			const auto tag = g_selfTest ? " (self-test)" : "";
			if (verdict.firstSight) {
				logger::info("water normals{} {:#x} clock={:.4f} form={:08X} material={:#x} state={} birth={} refs={} site={}", tag, normals, Clock(), FormOf(a_normals),
					material, Name(verdict.state), verdict.birth, a_normals->GetRefCount(), a_site);
			}
			LogDiverged(a_normals, material, verdict.state);
			if (!g_selfTest) {
				LogReflections();
			}

			std::array<std::uint8_t, sizeof(RE::BSWaterShaderMaterial)> block{};
			if (Stale(verdict.state)) {
				SafeCopy(block.data(), material, block.size());
			}
			a_update(a_normals);

			auto report = verdict;
			bool during = false;
			if (!Stale(verdict.state)) {
				report = g_tracker.Update(normals, material);  // counts a material freed while the game's update ran
				during = Stale(report.state);
				if (!during) {
					return;
				}
			}
			const bool first = during || report.staleUpdates == 1;
			if (!first && !std::has_single_bit(report.staleUpdates)) {
				return;
			}
			std::array<std::uint8_t, kScrollEnd - kScroll> after{};
			SafeCopy(after.data(), material + kScroll, after.size());
			logger::critical("water STALE WRITE{}{}: clock={:.4f} site={} thread={} normals={:#x} refs={} form={:08X} material={:#x} state={} birth={} staleUpdates={} freedMsAgo={}",
				tag, during ? " (freed during the update)" : "", Clock(), a_site, GetCurrentThreadId(), normals, a_normals->GetRefCount(), FormOf(a_normals), material,
				Name(report.state), report.birth, report.staleUpdates, GetTickCount64() - report.freed.tick);
			if (!during) {
				logger::critical("  material+0x100 before: {}", Hex(block, kScroll, after.size()));
			}
			logger::critical("  material+0x100 after:  {}", Hex(after, 0, after.size()));
			if (first) {
				if (!during) {
					for (std::size_t offset = 0; offset < block.size(); offset += 32) {
						logger::critical("  block+{:#05x} before: {}", offset, Hex(block, offset, 32));
					}
				}
				LogStack("freed by", report.freed);
				LogStack("written from", CaptureStack());
				LogSharers(a_normals);
			}
			spdlog::default_logger()->flush();
		}

		template <std::size_t I>
		void UpdateHook(RE::TESWaterNormals* a_normals)
		{
			OnUpdate(a_normals, kSites[I].name, g_update[I]);
		}

		RE::BSShaderMaterial* CreateHook(RE::BSShaderMaterial* a_this)
		{
			const auto material = g_create(a_this);
			if (material) {
				const auto birth = g_tracker.Created(reinterpret_cast<std::uintptr_t>(material));
				logger::info("water material{} {:#x} clock={:.4f} birth={} created by {}", g_selfTest ? " (self-test)" : "", reinterpret_cast<std::uintptr_t>(material),
					Clock(), birth, Callers(CaptureStack(), 1, 5));
			}
			return material;
		}

		void* DeleteMaterialHook(void* a_this, std::uint32_t a_flags)
		{
			const auto stack = CaptureStack();
			const auto tag = g_selfTest ? " (self-test)" : "";
			const auto freed = g_tracker.Destroyed(reinterpret_cast<std::uintptr_t>(a_this), stack);
			if (freed.birth != 0) {  // the others are the temporary materials of NIF loading, which no water object ever used
				logger::info("water material{} {:#x} clock={:.4f} birth={} freed by {}", tag, reinterpret_cast<std::uintptr_t>(a_this), Clock(), freed.birth,
					Callers(stack, 1, 6));
			}
			for (const auto holder : freed.holders) {
				// Another thread can destroy the TESWaterNormals now, so it is read as raw memory.
				std::uintptr_t waterType = 0;
				std::uint32_t  form = 0;
				if (SafeCopy(&waterType, holder + offsetof(RE::TESWaterNormals, waterType), sizeof(waterType)) && waterType != 0) {
					SafeCopy(&form, waterType + offsetof(RE::TESForm, formID), sizeof(form));
				}
				logger::critical("water DANGLING{}: clock={:.4f} material {:#x} freed while TESWaterNormals {:#x} (form {:08X}, refs {}) points at it", tag, Clock(),
					reinterpret_cast<std::uintptr_t>(a_this), holder, form, RefsOf(holder));
				LogStack("freed by", stack);
				spdlog::default_logger()->flush();
			}
			return g_deleteMaterial(a_this, a_flags);
		}

		void* DeleteNormalsHook(void* a_this, std::uint32_t a_flags)
		{
			if (g_tracker.HolderDestroyed(reinterpret_cast<std::uintptr_t>(a_this))) {
				logger::info("water normals {:#x} clock={:.4f} destroyed by {}", reinterpret_cast<std::uintptr_t>(a_this), Clock(), Callers(CaptureStack(), 1, 4));
			}
			return g_deleteNormals(a_this, a_flags);
		}

		// RemoveWater unregisters a TESWaterNormals when it removes the last water object that holds it. One that
		// is still registered with a single reference after a removal has no water object and waits for the next
		// system update to collect it. The game skips that update in an interior cell without water, and the
		// next water object of the type adopts whatever is registered, with the material pointer it has.
		void LogOrphans(RE::TESWaterSystem* a_system, const char* a_site)
		{
			static auto&        logged = *new std::set<std::pair<std::uintptr_t, std::uintptr_t>>;  // guarded by the water system's lock
			RE::BSSpinLockGuard                                        guard(a_system->lock);
			for (const auto& normals : a_system->waterNormals) {
				if (!normals) {
					continue;
				}
				const auto material = reinterpret_cast<std::uintptr_t>(normals->waterMaterial);
				if (normals->GetRefCount() != 1 || logged.size() >= 256 || !logged.emplace(reinterpret_cast<std::uintptr_t>(normals.get()), material).second) {
					continue;
				}
				++g_orphaned;
				logger::critical("water ORPHANED: clock={:.4f} after {}: TESWaterNormals {:#x} (form {:08X}) is registered with one reference; material={:#x} materialRefs={} water objects left={} enabled={} lastUpdateFrame={}",
					Clock(), a_site, reinterpret_cast<std::uintptr_t>(normals.get()), FormOf(normals.get()), material, RefsOf(material), a_system->waterObjects.size(),
					a_system->enabled, a_system->lastUpdateFrame);
				LogStack("seen from", CaptureStack());
				spdlog::default_logger()->flush();
			}
		}

		template <std::size_t I>
		bool RemoveHook(RE::TESWaterSystem* a_system, RE::NiAVObject* a_water)
		{
			const bool removed = g_remove(a_system, a_water);
			LogOrphans(a_system, kRemoveSites[I].name);
			return removed;
		}

		// RemoveWater takes a water object's TESWaterNormals away before it releases the object. An object that is
		// destroyed while it still holds one left the system by another way, which never unregisters the
		// TESWaterNormals.
		void* DeleteObjectHook(void* a_this, std::uint32_t a_flags)
		{
			static std::atomic<int> budget = 2000;
			const auto              normals = static_cast<const RE::TESWaterObject*>(a_this)->normals.get();
			if (normals && budget.fetch_sub(1) > 0) {
				logger::info("water object {:#x} clock={:.4f} destroyed holding TESWaterNormals {:#x} (form {:08X}, refs {}) by {}", reinterpret_cast<std::uintptr_t>(a_this),
					Clock(), reinterpret_cast<std::uintptr_t>(normals), FormOf(normals), normals->GetRefCount(), Callers(CaptureStack(), 1, 5));
			}
			return g_deleteObject(a_this, a_flags);
		}

		// The game's reset (REL::ID(36601)) can disable the water system with both flags set. That call clears the
		// water objects, reflections and displacements and leaves the TESWaterNormals registered.
		void DisableHook(RE::TESWaterSystem* a_system, bool a_clear, bool a_all)
		{
			const auto objects = a_system->waterObjects.size();
			const bool enabled = a_system->enabled;
			g_disable(a_system, a_clear, a_all);
			RE::BSSpinLockGuard guard(a_system->lock);
			const auto left = a_system->waterNormals.size();
			if (!enabled || left == 0) {
				logger::info("water disable by the game's reset: clock={:.4f} enabled {} -> {}, water objects {} -> {}, TESWaterNormals registered {}", Clock(), enabled,
					a_system->enabled, objects, a_system->waterObjects.size(), left);
				return;
			}
			g_leftover += left;
			logger::critical("water LEFTOVER: clock={:.4f} disable by the game's reset (clear={}, all={}) took water objects {} -> {} and left {} TESWaterNormals registered",
				Clock(), a_clear, a_all, objects, a_system->waterObjects.size(), left);
			for (const auto& normals : a_system->waterNormals) {
				const auto material = reinterpret_cast<std::uintptr_t>(normals->waterMaterial);
				logger::critical("  left registered: TESWaterNormals {:#x} form={:08X} refs={} material={:#x} materialRefs={}", reinterpret_cast<std::uintptr_t>(normals.get()),
					FormOf(normals.get()), normals->GetRefCount(), material, RefsOf(material));
			}
			LogStack("disabled from", CaptureStack());
			spdlog::default_logger()->flush();
		}
	}

	bool Install()
	{
		const REL::Relocation<std::uintptr_t> update{ REL::ID(32170) };
		const REL::Relocation<std::uintptr_t> disable{ REL::ID(32214) };
		const REL::Relocation<std::uintptr_t> reset{ REL::ID(36601), 0x56C };  // es-audit: ae-only 36601+0x56C calls 32214
		const auto calls = [](std::uintptr_t a_site, std::uintptr_t a_target) {
			return es::waterhooks::CallTarget(a_site) == a_target;
		};
		const auto fix = es::waterhooks::LoadedModule(L"ElderSoulsWaterMaterialFix.dll");
		const auto createdTarget = es::waterhooks::CheckedTarget(
			es::waterhooks::CallTarget(kSites[0].function.address() + kSites[0].offset), update.address(), fix);
		REL::Relocation<std::uintptr_t> normals{ RE::VTABLE_TESWaterNormals[0] };
		const REL::Relocation<std::uintptr_t> deleteNormals{ RELOCATION_ID(31449, 32254) };
		const auto normalsDestructor = es::waterhooks::FunctionTarget(
			*reinterpret_cast<const std::uintptr_t*>(normals.address()), deleteNormals.address(), fix);
		if (!createdTarget || !normalsDestructor || (createdTarget == update.address()) != (normalsDestructor == deleteNormals.address()) ||
			!calls(kSites[1].function.address() + kSites[1].offset, update.address())) {
			logger::error("Water watch refused: an update call or normals destructor has an unrecognized target.");
			return false;
		}
		if (!calls(reset.address(), disable.address())) {
			logger::error("Water watch refused: the game's reset does not call the water system's disable where expected.");
			return false;
		}
		const REL::Relocation<std::uintptr_t> remove{ REL::ID(32182) };
		for (const auto& site : kRemoveSites) {
			if (!calls(site.function.address() + site.offset, remove.address())) {
				logger::error("Water watch refused: {}+{:#x} does not call TESWaterSystem::RemoveWater.", site.name, site.offset);
				return false;
			}
		}
		// TESWaterNormals::Update+0x426 is `mulsd xmm2, [clock]`, its first read of the water clock.
		const auto                clockRead = update.address() + 0x426;
		constexpr std::uint8_t    mulsd[]{ 0xF2, 0x0F, 0x59, 0x15 };
		if (std::memcmp(reinterpret_cast<void*>(clockRead), mulsd, sizeof(mulsd)) != 0) {
			logger::error("Water watch refused: TESWaterNormals::Update does not read the water clock where expected.");
			return false;
		}
		g_clock = reinterpret_cast<const double*>(clockRead + 8 + *reinterpret_cast<std::int32_t*>(clockRead + 4));
		auto& trampoline = SKSE::GetTrampoline();
		g_engineUpdate = reinterpret_cast<Update*>(update.address());
		g_update[0] = reinterpret_cast<Update*>(createdTarget);
		g_update[1] = g_engineUpdate;
		g_deleteNormals = reinterpret_cast<Delete*>(normalsDestructor);
		trampoline.write_call<5>(kSites[0].function.address() + kSites[0].offset, UpdateHook<0>);
		trampoline.write_call<5>(kSites[1].function.address() + kSites[1].offset, UpdateHook<1>);
		g_disable = reinterpret_cast<Disable*>(trampoline.write_call<5>(reset.address(), DisableHook));
		g_remove = reinterpret_cast<Remove*>(trampoline.write_call<5>(kRemoveSites[0].function.address() + kRemoveSites[0].offset, RemoveHook<0>));
		trampoline.write_call<5>(kRemoveSites[1].function.address() + kRemoveSites[1].offset, RemoveHook<1>);

		REL::Relocation<std::uintptr_t> material{ RE::VTABLE_BSWaterShaderMaterial[0] };
		g_deleteMaterial = reinterpret_cast<Delete*>(material.write_vfunc(0, DeleteMaterialHook));
		g_create = reinterpret_cast<Create*>(material.write_vfunc(1, CreateHook));
		normals.write_vfunc(0, DeleteNormalsHook);
		REL::Relocation<std::uintptr_t> object{ RE::VTABLE_TESWaterObject[0] };
		g_deleteObject = reinterpret_cast<Delete*>(object.write_vfunc(0, DeleteObjectHook));
		return true;
	}

	// The self-test's own free and stale update are left out of the counts.
	std::string StatusJson()
	{
		const auto counts = g_tracker.Count();
		const auto selfTests = g_selfTests.load();
		return std::format(R"("water":{{"materialsCreated":{},"materialsFreed":{},"materialsLive":{},"normals":{},"diverged":{},"leftover":{},"orphaned":{},"reflectionsDangling":{},"dangling":{},"staleWrites":{},"selfTests":{}}})",
			counts.created, counts.freed, counts.live, counts.holders, g_diverged.load(), g_leftover.load(), g_orphaned.load(), g_reflections.load(),
			counts.dangling - selfTests, counts.staleUpdates - selfTests, selfTests);
	}

	std::uint64_t StaleWrites()
	{
		return g_tracker.Count().staleUpdates - g_selfTests.load();
	}

	std::string SelfTest()
	{
		if (!g_create) {
			return R"("waterSelftest":"skipped","reason":"the water watch is off")";
		}
		// The layout of TESWaterNormals with no water type: Update returns before it reads or writes anything else.
		std::array<std::uint64_t, sizeof(RE::TESWaterNormals) / sizeof(std::uint64_t)> buffer{};
		const auto holder = reinterpret_cast<RE::TESWaterNormals*>(buffer.data());
		const auto before = g_tracker.Count();
		g_selfTest = true;
		const auto material = CreateHook(nullptr);  // Create ignores its object
		if (!material) {
			g_selfTest = false;
			return R"("waterSelftest":"fail","reason":"the game created no material")";
		}
		buffer[offsetof(RE::TESWaterNormals, waterMaterial) / sizeof(std::uint64_t)] = reinterpret_cast<std::uint64_t>(material);
		OnUpdate(holder, "self-test", g_engineUpdate);
		const auto live = g_tracker.Peek(reinterpret_cast<std::uintptr_t>(holder)).state;
		DeleteMaterialHook(material, 1);
		OnUpdate(holder, "self-test", g_engineUpdate);
		const auto stale = g_tracker.Peek(reinterpret_cast<std::uintptr_t>(holder));
		g_tracker.HolderDestroyed(reinterpret_cast<std::uintptr_t>(holder));
		g_selfTest = false;
		++g_selfTests;
		const auto after = g_tracker.Count();
		const bool pass = material && live == State::kLive && stale.state == State::kFreed && stale.staleUpdates == 1 && stale.freed.depth > 0 &&
			after.dangling == before.dangling + 1 && after.staleUpdates == before.staleUpdates + 1;
		return std::format(R"("waterSelftest":"{}","material":"{:#x}","liveState":"{}","staleState":"{}","freeStackDepth":{},"freedBy":"{}")",
			pass ? "pass" : "fail", reinterpret_cast<std::uintptr_t>(material), Name(live), Name(stale.state), stale.freed.depth,
			stale.freed.depth > 1 ? Where(stale.freed.frames[1]) : "");
	}
}
