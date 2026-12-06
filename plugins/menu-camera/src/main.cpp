#include <array>
#include <cstring>

namespace
{
	using SetCameraFOV = void(RE::UI3DSceneManager*, float);
	SetCameraFOV* g_setCameraFOV{};

	void SetMistCameraFOV(RE::UI3DSceneManager* a_manager, float a_fov)
	{
		g_setCameraFOV(a_manager, a_fov);
		auto* camera = a_manager->GetRuntimeData().camera.get();
		if (!camera) {
			return;
		}
		auto& frustum = camera->GetRuntimeData2().viewFrustum;
		if (frustum.bOrtho || frustum.fTop <= 0.0F || frustum.fRight <= 0.0F) {
			return;
		}
		const auto aspect = frustum.fRight / frustum.fTop;
		if (aspect <= 16.0F / 9.0F) {
			return;
		}
		const auto vertical = frustum.fRight * (9.0F / 16.0F);
		frustum.fTop = vertical;
		frustum.fBottom = -vertical;
		frustum.fRight = vertical * aspect;
		frustum.fLeft = -frustum.fRight;
		RE::NiUpdateData update{};
		camera->Update(update);
	}

	bool Install()
	{
		if (REL::Module::get().version() != SKSE::RUNTIME_SSE_1_6_1170) {
			logger::critical("Menu camera refused: only Skyrim 1.6.1170 is audited.");
			return false;
		}
		const REL::Relocation<std::uintptr_t> thumbstick{ REL::ID(52310), 0x99 }; // es-audit: ae-only 52310+0x99 calls 52742
		const REL::Relocation<std::uintptr_t> mouse{ REL::ID(52311), 0x7F }; // es-audit: ae-only 52311+0x7F calls 52742
		const REL::Relocation<std::uintptr_t> setup{ REL::ID(52323), 0xA2 }; // es-audit: ae-only 52323+0xA2 calls 52742
		const REL::Relocation<std::uintptr_t> adjust{ REL::ID(52325), 0x35 }; // es-audit: ae-only 52325+0x35 calls 52742
		const REL::Relocation<SetCameraFOV*> original{ REL::ID(52742) };
		const REL::Relocation<std::uintptr_t> logoScale{ REL::RelocationID(51459, 52322), 0x3CA };
		constexpr std::array<std::uint8_t, 4> logoScaleBytes{ 0xF3, 0x0F, 0x59, 0xF7 };
		const REL::Relocation<std::uintptr_t> logoOffset{ REL::RelocationID(51459, 52322), 0xBC };
		constexpr std::array<std::uint8_t, 2> logoOffsetBytes{ 0x76, 0x2B };
		if (std::memcmp(reinterpret_cast<const void*>(logoScale.address()), logoScaleBytes.data(), logoScaleBytes.size()) != 0 ||
			std::memcmp(reinterpret_cast<const void*>(logoOffset.address()), logoOffsetBytes.data(), logoOffsetBytes.size()) != 0) {
			logger::critical("Menu camera refused: a MistMenu aspect-scaling instruction differs. No hooks installed.");
			return false;
		}
		const std::array sites{ mouse.address(), thumbstick.address(), setup.address(), adjust.address() };
		for (const auto site : sites) {
			const auto* bytes = reinterpret_cast<const std::uint8_t*>(site);
			std::int32_t displacement{};
			std::memcpy(&displacement, bytes + 1, sizeof(displacement));
			if (bytes[0] != 0xE8 || site + 5 + displacement != original.address()) {
				logger::critical("Menu camera refused: a MistMenu FOV call differs. No hooks installed.");
				return false;
			}
		}
		g_setCameraFOV = original.get();
		for (const auto site : sites) {
			SKSE::GetTrampoline().write_call<5>(site, SetMistCameraFOV);
		}
		REL::safe_fill(logoScale.address(), 0x90, logoScaleBytes.size());
		REL::safe_write(logoOffset.address(), std::uint8_t{ 0xEB });
		logger::info("Installed four MistMenu-only FOV calls and removed its wide-aspect model scale and offset factors; reference aspect is 16:9.");
		return true;
	}
}

SKSEPluginLoad(const SKSE::LoadInterface* a_skse)
{
	SKSE::Init(a_skse, { .logName = "ElderSoulsMenuCamera", .trampoline = true, .trampolineSize = 56 });
	spdlog::default_logger()->flush_on(spdlog::level::info);
	return Install();
}
