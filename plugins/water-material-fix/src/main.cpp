#include "Ownership.h"
#include "WaterHookTarget.h"

#include <array>
#include <cstring>
#include <memory>

namespace
{
	using Update = void(RE::TESWaterNormals*);
	using Construct = RE::TESWaterReflections*(RE::TESWaterReflections*, const RE::NiPlane&, RE::BSWaterShaderMaterial*, std::uint16_t, const char*);
	using Delete = void*(void*, std::uint32_t);
	using Release = void(void*, RE::BSShaderMaterial*);

	static_assert(sizeof(RE::BSWaterShaderMaterial) == 0x180);
	static_assert(offsetof(RE::TESWaterNormals, waterMaterial) == 0x28);
	static_assert(offsetof(RE::TESWaterReflections, waterMaterial) == 0x40);
	static_assert(offsetof(RE::BSShaderMaterial, texCoordOffset) == 0x0C);

	struct State
	{
		waterfix::Ownership ownership;
		std::shared_ptr<spdlog::logger> log;
	};

	// The hooks retain their map, mutex, logger, and sink through DLL static teardown.
	auto& g_state = *new State;
	Update* g_update{};
	Construct* g_construct{};
	Delete* g_deleteNormals{};
	Delete* g_deleteReflections{};
	Release* g_release{};
	void** g_cache{};

	void LogCounts(const char* a_event)
	{
		const auto counts = g_state.ownership.Snapshot();
		g_state.log->info("water ownership {}: held={} released={} duplicate={} missing={} null={} live={}",
			a_event, counts.held, counts.released, counts.duplicate, counts.missing, counts.nullMaterial, counts.live);
	}

	void ReleaseMaterial(std::uintptr_t a_material)
	{
		// The cache is disabled only during process shutdown. Its release is then a no-op.
		g_release(*g_cache, reinterpret_cast<RE::BSShaderMaterial*>(a_material));
	}

	void Hold(void* a_holder, RE::BSWaterShaderMaterial* a_material)
	{
		const auto previous = g_state.ownership.Hold(reinterpret_cast<std::uintptr_t>(a_holder), reinterpret_cast<std::uintptr_t>(a_material),
			[](std::uintptr_t a_pointer) { reinterpret_cast<RE::BSWaterShaderMaterial*>(a_pointer)->IncRef(); }, ReleaseMaterial);
		if (previous) {
			g_state.log->error("Duplicate water holder {:#x}; released its previous material {:#x}.", reinterpret_cast<std::uintptr_t>(a_holder), previous);
		}
		LogCounts("hold");
	}

	void UpdateCreatedNormals(RE::TESWaterNormals* a_normals)
	{
		Hold(a_normals, a_normals->waterMaterial);
		g_update(a_normals);
	}

	RE::TESWaterReflections* ConstructReflections(RE::TESWaterReflections* a_self, const RE::NiPlane& a_plane,
		RE::BSWaterShaderMaterial* a_material, std::uint16_t a_flags, const char* a_texture)
	{
		const auto holder = g_construct(a_self, a_plane, a_material, a_flags, a_texture);
		if (holder) {
			Hold(holder, holder->waterMaterial);
		}
		return holder;
	}

	template <bool Reflections>
	void* DeleteHolder(void* a_holder, std::uint32_t a_flags)
	{
		const auto result = g_state.ownership.Destroy(reinterpret_cast<std::uintptr_t>(a_holder),
			[&] { return (Reflections ? g_deleteReflections : g_deleteNormals)(a_holder, a_flags); }, ReleaseMaterial);
		LogCounts(Reflections ? "reflections destroyed" : "normals destroyed");
		return result;
	}

	bool Install()
	{
		if (REL::Module::get().version() != SKSE::RUNTIME_SSE_1_6_1170) {
			g_state.log->critical("Water material fix refused: only Skyrim 1.6.1170 is audited.");
			return false;
		}
		const REL::Relocation<std::uintptr_t> normalsCall{ REL::ID(32179), 0xA04 }; // es-audit: ae-only 32179+0xA04 calls 32170
		const REL::Relocation<std::uintptr_t> reflectionsCall{ REL::ID(32179), 0x770 }; // es-audit: ae-only 32179+0x770 calls 32158
		const REL::Relocation<std::uintptr_t> update{ REL::ID(32170) };
		const REL::Relocation<std::uintptr_t> construct{ REL::ID(32158) };
		const REL::Relocation<std::uintptr_t> deleteNormals{ RELOCATION_ID(31449, 32254) };
		const REL::Relocation<std::uintptr_t> deleteReflections{ RELOCATION_ID(31451, 32256) };
		REL::Relocation<std::uintptr_t> normalsTable{ RE::VTABLE_TESWaterNormals[0] };
		REL::Relocation<std::uintptr_t> reflectionsTable{ RE::VTABLE_TESWaterReflections[0] };
		const auto watch = es::waterhooks::LoadedModule(L"ElderSoulsVMWatch.dll");
		const auto normalsTarget = es::waterhooks::CheckedTarget(es::waterhooks::CallTarget(normalsCall.address()), update.address(), watch);
		const auto normalsDestructor = es::waterhooks::FunctionTarget(*reinterpret_cast<const std::uintptr_t*>(normalsTable.address()), deleteNormals.address(), watch);
		if (!normalsTarget || !normalsDestructor || (normalsTarget == update.address()) != (normalsDestructor == deleteNormals.address()) ||
			es::waterhooks::CallTarget(reflectionsCall.address()) != construct.address() ||
			*reinterpret_cast<const std::uintptr_t*>(reflectionsTable.address()) != deleteReflections.address()) {
			g_state.log->critical("Water material fix refused: a call opcode, call target or holder vtable differs. No hooks installed.");
			return false;
		}
		const REL::Relocation<std::uintptr_t> normalsStore{ REL::ID(32179), 0x96C };
		const REL::Relocation<std::uintptr_t> reflectionsStore{ REL::ID(32158), 0x8F };
		constexpr std::array<std::uint8_t, 4> normalsBytes{ 0x48, 0x89, 0x7B, 0x28 };
		constexpr std::array<std::uint8_t, 4> reflectionsBytes{ 0x48, 0x89, 0x5F, 0x40 };
		if (std::memcmp(reinterpret_cast<const void*>(normalsStore.address()), normalsBytes.data(), normalsBytes.size()) != 0 ||
			std::memcmp(reinterpret_cast<const void*>(reflectionsStore.address()), reflectionsBytes.data(), reflectionsBytes.size()) != 0) {
			g_state.log->critical("Water material fix refused: a material store differs. No hooks installed.");
			return false;
		}
		g_update = reinterpret_cast<Update*>(normalsTarget);
		g_construct = reinterpret_cast<Construct*>(construct.address());
		g_deleteNormals = reinterpret_cast<Delete*>(normalsDestructor);
		g_deleteReflections = reinterpret_cast<Delete*>(deleteReflections.address());
		g_release = REL::Relocation<Release*>{ RELOCATION_ID(100935, 107720) }.get();
		g_cache = REL::Relocation<void**>{ RELOCATION_ID(517047, 403555) }.get();
		SKSE::GetTrampoline().write_call<5>(normalsCall.address(), UpdateCreatedNormals);
		SKSE::GetTrampoline().write_call<5>(reflectionsCall.address(), ConstructReflections);
		normalsTable.write_vfunc(0, DeleteHolder<false>);
		reflectionsTable.write_vfunc(0, DeleteHolder<true>);
		g_state.log->info("Water material fix installed: normals +0x28 and reflections +0x40 own cache references.");
		LogCounts("installed");
		return true;
	}
}

SKSEPluginLoad(const SKSE::LoadInterface* a_skse)
{
	SKSE::Init(a_skse, { .logName = "ElderSoulsWaterMaterialFix", .trampoline = true, .trampolineSize = 28 });
	g_state.log = spdlog::default_logger();
	g_state.log->flush_on(spdlog::level::info);
	if (!Install()) {
		return false;
	}
	SKSE::GetMessagingInterface()->RegisterListener([](SKSE::MessagingInterface::Message* a_message) {
		if (a_message->type == SKSE::MessagingInterface::kPostLoad && GetModuleHandleW(L"WaterReflectionsEngineFix.dll")) {
			g_state.log->warn("WaterReflectionsEngineFix.dll is also loaded. Elder Souls already fixes both water material holders; do not install the upstream fix with this list.");
		}
		if (a_message->type == SKSE::MessagingInterface::kSaveGame || a_message->type == SKSE::MessagingInterface::kPostLoadGame ||
			a_message->type == SKSE::MessagingInterface::kNewGame) {
			LogCounts("game event");
		}
	});
	return true;
}
