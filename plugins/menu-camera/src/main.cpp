#include <array>
#include <cstring>
#include <atomic>
#include <Windows.h>
#include <SimpleIni.h>
#include <Psapi.h>

#include "Readiness.h"

namespace
{
	using SetCameraFOV = void(RE::UI3DSceneManager*, float);
	SetCameraFOV* g_setCameraFOV{};

	using EnbCallback = void(WINAPI*)(long);
	using EnbSetCallback = void (*)(EnbCallback);
	using EnbGetLong = long (*)();
	using EnbGetRenderInfo = void* (*)();
	EnbGetRenderInfo g_getRenderInfo{};
	std::atomic<std::uint64_t> g_effectsFrame{};
	bool g_hasEnb{};
	MenuReadiness::Mode g_fadeMode = MenuReadiness::Mode::Auto;
	std::uint64_t g_menuOpened{};
	bool g_pendingSent{};
	bool g_readySent{};
	using AdvanceMovie = void(RE::MainMenu*, float, std::uint32_t);
	AdvanceMovie* g_advanceMovie{};
	using PostCreate = void(RE::MainMenu*);
	PostCreate* g_postCreate{};
	using PostDisplay = void(RE::MistMenu*);
	PostDisplay* g_postDisplay{};
	std::atomic<bool> g_coverReleased{};

	void SetCoverReleased(bool a_released, const char* a_reason)
	{
		if (g_coverReleased.exchange(a_released, std::memory_order_acq_rel) != a_released &&
			g_fadeMode != MenuReadiness::Mode::Off) {
			logger::info("Native cover {} at tick {} ({}).", a_released ? "disarmed" : "armed", GetTickCount64(), a_reason);
		}
	}

	void DisplayMist(RE::MistMenu* a_menu)
	{
		g_postDisplay(a_menu);
		if (g_fadeMode == MenuReadiness::Mode::Off || g_coverReleased.load(std::memory_order_acquire)) {
			return;
		}
		auto* renderer = RE::BSGraphics::Renderer::GetSingleton();
		if (!renderer) {
			return;
		}
		renderer->Lock();
		auto& data = renderer->GetRuntimeData();
		auto* target = data.renderWindows[0].renderView;
		if (data.context && target) {
			constexpr float black[]{ 0.0F, 0.0F, 0.0F, 1.0F };
			data.context->ClearRenderTargetView(target, black);
		}
		renderer->Unlock();
	}

	void WINAPI EnbFrame(long a_type)
	{
		static std::atomic<std::uint32_t> observed{};
		if (a_type > 0 && a_type <= 8 && a_type != 6 &&
			!(observed.fetch_or(1U << a_type, std::memory_order_relaxed) & (1U << a_type))) {
			logger::info("ENB callback {} at tick {}.", a_type, GetTickCount64());
		}
		if (a_type == 6 || a_type == 7) {
			g_effectsFrame.store(0, std::memory_order_release);
		} else if (a_type == 1 && g_effectsFrame.load(std::memory_order_relaxed) == 0 && g_getRenderInfo()) {
			const auto now = GetTickCount64();
			g_effectsFrame.store(now, std::memory_order_release);
			logger::info("ENB first EndFrame with render info at tick {}.", now);
		}
	}

	void DetectEnb()
	{
		std::array<HMODULE, 1024> modules{};
		DWORD bytes{};
		if (!K32EnumProcessModules(GetCurrentProcess(), modules.data(), sizeof(modules), &bytes)) {
			logger::warn("Could not enumerate renderer modules; using the timed menu hold.");
			return;
		}
		const auto count = std::min<std::size_t>(bytes / sizeof(HMODULE), modules.size());
		for (std::size_t i = 0; i < count; ++i) {
			const auto module = modules[i];
			const auto sdk = reinterpret_cast<EnbGetLong>(GetProcAddress(module, "ENBGetSDKVersion"));
			if (!sdk) {
				continue;
			}
			const auto version = reinterpret_cast<EnbGetLong>(GetProcAddress(module, "ENBGetVersion"));
			const auto game = reinterpret_cast<EnbGetLong>(GetProcAddress(module, "ENBGetGameIdentifier"));
			const auto callback = reinterpret_cast<EnbSetCallback>(GetProcAddress(module, "ENBSetCallbackFunction"));
			const auto renderInfo = reinterpret_cast<EnbGetRenderInfo>(GetProcAddress(module, "ENBGetRenderInfo"));
			if (!version || !game || !callback || !renderInfo || sdk() < 1001 || sdk() >= 2000 || game() != 0x10000006) {
				continue;
			}
			g_getRenderInfo = renderInfo;
			g_hasEnb = true;
			logger::info("ENB version {}, SDK {}; registering callback at tick {}.", version(), sdk(), GetTickCount64());
			callback(EnbFrame);
			return;
		}
		logger::info("No compatible ENB exports; menu hold is {} ms.", MenuReadiness::kTimedHoldMs);
	}
	void CreateMainMenu(RE::MainMenu* a_menu)
	{
		g_postCreate(a_menu);
		g_menuOpened = 0;
		g_pendingSent = false;
		SetCoverReleased(false, "MainMenu PostCreate");
		g_readySent = false;
	}


	void AdvanceMainMenu(RE::MainMenu* a_menu, float a_interval, std::uint32_t a_currentTime)
	{
		g_advanceMovie(a_menu, a_interval, a_currentTime);
		auto* movie = a_menu->uiMovie.get();
		if (!movie) {
			return;
		}
		const auto now = GetTickCount64();
		if (g_menuOpened == 0) {
			g_menuOpened = now;
			g_pendingSent = false;
			g_readySent = false;
			logger::info("Main menu movie began at tick {}.", now);
		}
		if (g_fadeMode != MenuReadiness::Mode::Off && !g_pendingSent && !g_readySent) {
			g_pendingSent = movie->Invoke("_root.ESMenuPending", nullptr, nullptr, 0);
			if (g_pendingSent) {
				logger::info("ESMenuPending invoked at tick {}.", now);
				SetCoverReleased(true, "movie handoff");
			}
		}
		if (!g_pendingSent && now - g_menuOpened >= MenuReadiness::kTimedHoldMs) {
			SetCoverReleased(true, "movie without handoff");
		}
		if (!g_readySent && MenuReadiness::ShouldReveal(now, g_menuOpened, g_fadeMode, g_hasEnb, g_effectsFrame.load(std::memory_order_acquire))) {
			g_readySent = movie->Invoke("_root.ESMenuReady", nullptr, nullptr, 0);
			if (g_readySent) {
				logger::info("ESMenuReady invoked at tick {}, {} ms after movie began.", now, now - g_menuOpened);
			}
		}
	}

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
		REL::Relocation<std::uintptr_t> mainMenu{ RE::MainMenu::VTABLE[0] };
		g_advanceMovie = reinterpret_cast<AdvanceMovie*>(mainMenu.write_vfunc(0x05, AdvanceMainMenu));
		REL::Relocation<std::uintptr_t> mistMenu{ RE::MistMenu::VTABLE[0] };
		g_postDisplay = reinterpret_cast<PostDisplay*>(mistMenu.write_vfunc(0x06, DisplayMist));
		SKSE::GetMessagingInterface()->RegisterListener([](SKSE::MessagingInterface::Message* a_message) {
			if (a_message->type == SKSE::MessagingInterface::kPreLoadGame || a_message->type == SKSE::MessagingInterface::kNewGame) {
				const auto wasReleased = g_coverReleased.load(std::memory_order_acquire);
				SetCoverReleased(true, "load/new-game message");
				logger::info("Native cover load/new-game message {} at tick {}, already released {}.",
					a_message->type, GetTickCount64(), wasReleased);
			}
		});
		g_postCreate = reinterpret_cast<PostCreate*>(mainMenu.write_vfunc(0x02, CreateMainMenu));
		CSimpleIniA ini;
		ini.SetUnicode();
		ini.LoadFile("Data/SKSE/Plugins/ElderSoulsMenuCamera.ini");
		const auto* mode = ini.GetValue("MenuFade", "Mode", "auto");
		g_fadeMode = MenuReadiness::ParseMode(mode);
		logger::info("MenuFade mode is {}.", g_fadeMode == MenuReadiness::Mode::Off ? "off" :
			g_fadeMode == MenuReadiness::Mode::Timed ? "timed" : "auto");
		logger::info("Native cover {} at tick {} (boot).",
			g_fadeMode == MenuReadiness::Mode::Off ? "disabled" : "armed", GetTickCount64());
		if (g_fadeMode == MenuReadiness::Mode::Auto) {
			DetectEnb();
		}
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
