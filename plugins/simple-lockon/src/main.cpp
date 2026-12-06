#include "MainThreadQueue.h"
#include <atomic>
#include <Windows.h>
#include <xbyak/xbyak.h>
#include <cmath>
#include <filesystem>
#include <numbers>
#include <bit>

namespace
{
	constexpr double pi = std::numbers::pi;
	std::wstring ini;
	constexpr auto menuName = "LockOnMenu";
	std::uint32_t hotkey = 42;
	std::uint32_t maxDistance = 2048;
	bool onlyHostile = true;
	bool excludeEssential = true;
	RE::ActorHandle target;
	bool locked = false;
	std::atomic_bool deathCloseRequested{};

	double Relative(double a)
	{
		while (a > pi) a -= 2 * pi;
		while (a < -pi) a += 2 * pi;
		return a;
	}

	double Absolute(double a)
	{
		while (a < 0) a += 2 * pi;
		while (a > 2 * pi) a -= 2 * pi;
		return a;
	}

	std::wstring IniPath()
	{
		HMODULE module{};
		if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, reinterpret_cast<LPCWSTR>(&hotkey), &module)) return {};
		std::wstring path(MAX_PATH, L'\0');
		path.resize(GetModuleFileNameW(module, path.data(), MAX_PATH));
		return std::filesystem::path(path).replace_filename(L"SimpleLockOn.ini").wstring();
	}

	bool InFurniture(RE::Actor* actor)
	{
		return actor->AsActorState()->GetSitSleepState() != RE::SIT_SLEEP_STATE::kNormal;
	}

	RE::ThirdPersonState* Third(RE::PlayerCamera* camera)
	{
		return static_cast<RE::ThirdPersonState*>(camera->GetRuntimeData().cameraStates[RE::CameraState::kThirdPerson].get());
	}

	RE::FirstPersonState* First(RE::PlayerCamera* camera)
	{
		return static_cast<RE::FirstPersonState*>(camera->GetRuntimeData().cameraStates[RE::CameraState::kFirstPerson].get());
	}

	RE::NiPoint3 CameraPosition(RE::PlayerCamera* camera, RE::PlayerCharacter* player)
	{
		if (camera->IsInFirstPerson()) {
			if (camera->cameraRoot) return camera->cameraRoot->world.translate;
			if (auto node = First(camera)->firstPersonCameraObj) {
				auto pos = player->GetPosition();
				pos.z += node->local.translate.z;
				return pos;
			}
			return player->GetLookingAtLocation();
		}
		if (camera->IsInThirdPerson()) {
			RE::NiPoint3 pos;
			Third(camera)->GetTranslation(pos);
			return pos;
		}
		auto pos = player->GetPosition();
		pos.z = player->GetLookingAtLocation().z;
		return pos;
	}

	struct Angles { double yaw; double pitch; double roll; };

	Angles CameraAngles(RE::PlayerCamera* camera, RE::PlayerCharacter* player)
	{
		if (camera->IsInFirstPerson()) {
			if (auto node = First(camera)->firstPersonCameraObj) {
				const auto& m = node->world.rotate;
				float pitch, yaw, roll;
				if (std::abs(m.entry[2][1] - 1.0) < 0.001) {
					pitch = static_cast<float>(pi / 2); roll = 0; yaw = std::atan2(m.entry[1][0], m.entry[0][0]);
				} else if (std::abs(m.entry[2][1] + 1.0) < 0.001) {
					pitch = static_cast<float>(-pi / 2); roll = 0; yaw = std::atan2(m.entry[1][0], m.entry[0][0]);
				} else {
					pitch = std::asin(m.entry[2][1]);
					roll = std::atan2(-m.entry[2][0], m.entry[2][2]);
					yaw = std::atan2(-m.entry[0][1], m.entry[1][1]);
				}
				return { static_cast<float>(Absolute(-yaw)), player->GetAngleX() - pitch, roll };
			}
		} else if (camera->IsInThirdPerson()) {
			return { player->GetAngleZ() + Third(camera)->freeRotation.x, player->GetAngleX() + Third(camera)->freeRotation.y, 0 };
		}
		return { player->GetAngleZ(), player->GetAngleX(), player->GetAngleY() };
	}

	RE::NiPoint3 TargetPoint(RE::Actor* actor)
	{
		auto race = actor->GetRace();
		auto root = actor->Get3D2();
		if (race && race->bodyPartData && root) {
			auto part = race->bodyPartData->parts[0];
			if (part && !part->targetName.empty()) {
				if (auto node = root->GetObjectByName(part->targetName)) return node->world.translate;
			}
		}
		return actor->GetLookingAtLocation();
	}

	void Message(RE::UI_MESSAGE_TYPE type)
	{
		if (auto queue = RE::UIMessageQueue::GetSingleton()) queue->AddMessage(menuName, type, nullptr);
	}

	void Close()
	{
		deathCloseRequested.store(false, std::memory_order_relaxed);
		if (auto controls = RE::PlayerControls::GetSingleton(); controls && controls->lookHandler) {
			controls->lookHandler->inputEventHandlingEnabled = true;
		}
		target.reset();
		locked = false;
		Message(RE::UI_MESSAGE_TYPE::kHide);
	}

	void DrainDeathClose()
	{
		if (deathCloseRequested.exchange(false, std::memory_order_relaxed)) Close();
	}

	class LockOnMenu final : public RE::IMenu
	{
	public:
		RE::GFxValue widget;

		LockOnMenu()
		{
			if (RE::BSScaleformManager::GetSingleton()->LoadMovie(this, uiMovie, "SimpleLockOn", RE::GFxMovieView::ScaleModeType::kNoScale, 0.0F)) {
				menuFlags = static_cast<RE::UI_MENU_FLAGS>(0x18902);
				depthPriority = static_cast<RE::UI_DEPTH_PRIORITY>(2);
				inputContext = static_cast<Context>(0x12);
				uiMovie->GetVariable(&widget, "_root.widgetHolder");
				Message(RE::UI_MESSAGE_TYPE::kShow);
			} else {
				logger::error("Unable to load Interface/SimpleLockOn.swf");
			}
		}

		static LockOnMenu* Get()
		{
			static auto instance = [] {
				auto menu = new LockOnMenu;
				menu->AddRef();  // A process-lifetime singleton: hide messages must not free it.
				return menu;
			}();
			return instance;
		}

		static RE::IMenu* Create() { return Get(); }

		RE::UI_MESSAGE_RESULTS ProcessMessage(RE::UIMessage& message) override
		{
			if (uiMovie) {
				RE::GFxValue arg;
				if (message.type == RE::UI_MESSAGE_TYPE::kShow) {
					if (auto actor = target.get()) {
						arg.SetString(actor->GetDisplayFullName());
						widget.Invoke("setTargetName", nullptr, &arg, 1);
					}
				} else if (message.type == RE::UI_MESSAGE_TYPE::kHide) {
					arg.SetString("");
					widget.Invoke("setTargetName", nullptr, &arg, 1);
				}
			}
			return RE::UI_MESSAGE_RESULTS::kPassOn;
		}

		// Both no-ops: the engine never advances this movie or sets its platform.
		void AdvanceMovie(float, std::uint32_t) override {}
		void RefreshPlatform() override {}
	};

	struct Geometry
	{
		double distance;
		double yaw;
		double pitch;
	};

	Geometry Facing(const RE::NiPoint3& point, const RE::NiPoint3& camera)
	{
		const auto v = point - camera;
		const auto horizontal = std::sqrt(v.x * v.x + v.y * v.y);
		return { std::sqrt(horizontal * horizontal + v.z * v.z), std::atan2(v.x, v.y), std::atan2(-v.z, horizontal) };
	}

	void UpdateCamera()
	{
		auto ui = RE::UI::GetSingleton();
		if (!ui || ui->IsMenuOpen(RE::DialogueMenu::MENU_NAME)) return;
		auto menu = LockOnMenu::Get();
		if (!locked) return;
		auto actor = target.get();
		auto player = RE::PlayerCharacter::GetSingleton();
		auto camera = RE::PlayerCamera::GetSingleton();
		if (!player || !camera) return;
		if (!actor || !actor->Get3D2() || actor->IsDead(true) || player->IsInKillMove()) {
			Close();
			return;
		}
		const auto facing = Facing(TargetPoint(actor.get()), CameraPosition(camera, player));
		const auto angles = CameraAngles(camera, player);
		const auto yaw = Relative(facing.yaw - angles.yaw);
		const auto pitch = Relative(facing.pitch - angles.pitch);
		static double width = 0, height = 0;
		if (height == 0) {
			const auto w = RE::GetINISetting("iSize W:Display");
			const auto h = RE::GetINISetting("iSize H:Display");
			width = w ? w->data.u : 0;
			height = h ? h->data.u : 0;
		}
		const auto depth = facing.distance * std::cos(yaw) * std::cos(pitch);
		auto x = facing.distance * std::sin(yaw);
		auto y = facing.distance * std::sin(pitch);
		if (std::abs(angles.roll) > 0) {
			const auto oldX = x;
			x = oldX * std::cos(angles.roll) - y * std::sin(angles.roll);
			y = y * std::cos(angles.roll) + oldX * std::sin(angles.roll);
		}
		const auto f = 1 / std::tan(camera->GetRuntimeData2().worldFOV * pi / 360);
		RE::GFxValue args[3];
		args[0].SetNumber(x / depth * f * 800 / width * height);
		args[1].SetNumber(y / depth * f * 480);
		args[2].SetNumber(facing.distance);
		if (menu->uiMovie) {
			menu->widget.Invoke("setTargetPos", nullptr, args, 3);
			if (!menu->uiMovie->GetVisible()) menu->uiMovie->SetVisible(true);
		}

		// Engine flag that stays zero while the player camera's rotation is interpolating.
		static REL::Relocation<const std::uint8_t*> gate{ RELOCATION_ID(509307, 381594), REL::Relocate(0x1C, 0) };
		if (*gate == 0) return;
		const auto newYaw = Absolute(player->GetAngleZ() + Relative(facing.yaw - player->GetAngleZ()) / 1.5);
		const auto newPitch = static_cast<float>(Relative(player->GetAngleX() + Relative(facing.pitch - player->GetAngleX()) / 1.5));
		if (InFurniture(player)) {
			if (camera->IsInFirstPerson()) {
				First(camera)->sittingRotation = static_cast<float>(newYaw - player->GetHeading(false));
				player->SetLooking(newPitch);
				return;
			}
			if (camera->IsInThirdPerson()) {
				Third(camera)->freeRotation = { static_cast<float>(newYaw - camera->GetRuntimeData2().yaw), 0 };
				return;
			}
		} else if (camera->IsInThirdPerson()) {
			Third(camera)->freeRotation = { 0, 0 };
		}
		player->SetHeading(static_cast<float>(newYaw));
		player->SetLooking(newPitch);
	}

	std::uint32_t MacroCode(RE::ButtonEvent* event)
	{
		auto code = event->GetIDCode();
		if (event->device == RE::INPUT_DEVICE::kMouse) return code + 256;
		if (event->device != RE::INPUT_DEVICE::kGamepad) return code;
		constexpr std::uint32_t masks[]{ 1, 2, 4, 8, 0x10, 0x20, 0x40, 0x80, 0x100, 0x200, 0x1000, 0x2000, 0x4000, 0x8000, 9, 10 };
		for (std::uint32_t i = 0; i < std::size(masks); ++i) if (code == masks[i]) return 266 + i;
		return 282;
	}

	void Toggle()
	{
		auto camera = RE::PlayerCamera::GetSingleton();
		auto ui = RE::UI::GetSingleton();
		auto controlMap = RE::ControlMap::GetSingleton();
		static REL::Relocation<const bool*> menuMode1{ RELOCATION_ID(516934, 403436) };
		static REL::Relocation<const bool*> menuMode2{ RELOCATION_ID(516935, 403437) };
		if (!camera || !ui || !controlMap || camera->IsInFreeCameraMode() || controlMap->textEntryCount != 0 || *menuMode1 || *menuMode2 || ui->IsMenuOpen(RE::DialogueMenu::MENU_NAME)) return;
		if (!LockOnMenu::Get()->uiMovie) return;
		if (locked) { Close(); return; }
		auto player = RE::PlayerCharacter::GetSingleton();
		auto processes = RE::ProcessLists::GetSingleton();
		if (!player || !processes || player->IsOnMount() || player->IsInKillMove() || InFurniture(player)) return;
		const auto position = CameraPosition(camera, player);
		RE::Actor* best = nullptr;
		double bestScore = std::numeric_limits<double>::infinity();
		for (const auto& handle : processes->highActorHandles) {
			auto actor = handle.get();
			if (!actor || !actor->Get3D2() || actor->IsDead(true) || actor->IsChild()) continue;
			bool unused = false;
			if (!player->HasLineOfSight(actor.get(), unused)) continue;
			if (excludeEssential && actor->IsEssential()) continue;
			if (onlyHostile && !player->IsHostileToActor(actor.get())) continue;
			const auto point = TargetPoint(actor.get());
			const float dx = point.x - position.x, dy = point.y - position.y, dz = point.z - position.z;
			const float horizontal = dy * dy + dx * dx;
			const float distance = std::sqrt(dz * dz + horizontal);
			if (maxDistance < 2048) maxDistance = 2048;
			if (!(distance <= static_cast<float>(maxDistance))) continue;
			const auto angles = CameraAngles(camera, player);
			const auto yaw = static_cast<float>(Relative(std::atan2(dx, dy) - static_cast<float>(angles.yaw)));
			const auto pitch = static_cast<float>(Relative(std::atan2(-dz, std::sqrt(horizontal)) - static_cast<float>(angles.pitch)));
			if (!(std::abs(yaw) < static_cast<float>(camera->GetRuntimeData2().worldFOV / 180.0 * pi * 0.5))) continue;
			const double score = std::sqrt(pitch * pitch + yaw * yaw);
			if (score >= 0 && (!best || score < bestScore || (score == bestScore && std::less<RE::Actor*>{}(actor.get(), best)))) {
				best = actor.get(); bestScore = score; target = handle;
			}
		}
		if (!best) return;
		locked = true;
		if (auto controls = RE::PlayerControls::GetSingleton(); controls && controls->lookHandler) controls->lookHandler->inputEventHandlingEnabled = false;
		Message(RE::UI_MESSAGE_TYPE::kShow);
	}

	class Events final : public RE::BSTEventSink<RE::InputEvent*>, public RE::BSTEventSink<RE::TESDeathEvent>, public RE::BSTEventSink<RE::MenuOpenCloseEvent>
	{
	public:
		RE::BSEventNotifyControl ProcessEvent(RE::InputEvent* const* inputEvents, RE::BSTEventSource<RE::InputEvent*>*) override
		{
			for (auto event = inputEvents ? *inputEvents : nullptr; event; event = event->next) {
				if (auto button = event->AsButtonEvent(); button && std::bit_cast<std::uint32_t>(button->Value()) != 0 && button->HeldDuration() == 0) {
					const auto code = MacroCode(button);
					if (code <= 281 && code == hotkey) Toggle();
				}
			}
			return RE::BSEventNotifyControl::kContinue;
		}
		RE::BSEventNotifyControl ProcessEvent(const RE::TESDeathEvent* event, RE::BSTEventSource<RE::TESDeathEvent>*) override
		{
			if (event && event->actorDying.get() == RE::PlayerCharacter::GetSingleton()) deathCloseRequested.store(true, std::memory_order_relaxed);
			return RE::BSEventNotifyControl::kContinue;
		}
		RE::BSEventNotifyControl ProcessEvent(const RE::MenuOpenCloseEvent* event, RE::BSTEventSource<RE::MenuOpenCloseEvent>*) override
		{
			auto movie = LockOnMenu::Get()->uiMovie;
			if (!event || !locked) return RE::BSEventNotifyControl::kContinue;
			auto ui = RE::UI::GetSingleton();
			if (!ui) return RE::BSEventNotifyControl::kContinue;
			if (event->opening) {
				if (auto menu = ui->GetMenu(event->menuName); menu && menu->menuFlags.any(RE::UI_MENU_FLAGS::kPausesGame, RE::UI_MENU_FLAGS::kDontHideCursorWhenTopmost) && movie) movie->SetVisible(false);
			} else {
				auto topic = RE::MenuTopicManager::GetSingleton();
				if (topic && !topic->menuOpen && ui->numPausesGame == 0 && movie && !movie->GetVisible()) movie->SetVisible(true);
				if (event->menuName == RE::LoadingMenu::MENU_NAME && !ui->IsMenuOpen(RE::MainMenu::MENU_NAME)) Close();
			}
			return RE::BSEventNotifyControl::kContinue;
		}
	} events;

	void Setup(RE::PlayerControls* controls)
	{
		deathCloseRequested.store(false, std::memory_order_relaxed);
		static REL::Relocation<RE::PlayerControls**> singleton{ RELOCATION_ID(514706, 400864) };
		*singleton = controls;
		if (auto input = RE::BSInputDeviceManager::GetSingleton()) input->AddEventSink(static_cast<RE::BSTEventSink<RE::InputEvent*>*>(&events));
		RE::ScriptEventSourceHolder::GetSingleton()->AddEventSink<RE::TESDeathEvent>(&events);
		if (auto ui = RE::UI::GetSingleton()) {
			ui->Register(menuName, LockOnMenu::Create);
			ui->AddEventSink<RE::MenuOpenCloseEvent>(&events);
		}
	}

	void Teardown()
	{
		if (auto input = RE::BSInputDeviceManager::GetSingleton()) input->RemoveEventSink(static_cast<RE::BSTEventSink<RE::InputEvent*>*>(&events));
		RE::ScriptEventSourceHolder::GetSingleton()->RemoveEventSink<RE::TESDeathEvent>(&events);
		deathCloseRequested.store(false, std::memory_order_relaxed);
		if (auto ui = RE::UI::GetSingleton()) ui->RemoveEventSink<RE::MenuOpenCloseEvent>(&events);
	}

	bool SetVariable(const char* name, int value)
	{
		const wchar_t* key = nullptr;
		if (name[0] == 'b') {
			value = value != 0;
			if (_stricmp(name, "bOnlyHostile") == 0) { onlyHostile = value != 0; key = L"bOnlyHostile"; }
			else if (_stricmp(name, "bEssentialActor") == 0) { excludeEssential = value != 0; key = L"bEssentialActor"; }
		} else if (name[0] == 'u') {
			if (_stricmp(name, "uHotKey") == 0) { hotkey = static_cast<std::uint32_t>(value); key = L"uHotKey"; }
			else if (_stricmp(name, "uMaxDistance") == 0) { value = (std::max)(value, 2048); maxDistance = static_cast<std::uint32_t>(value); key = L"uMaxDistance"; }
		}
		if (!key) return false;
		WritePrivateProfileStringW(L"Settings", key, std::to_wstring(value).c_str(), ini.c_str());
		logger::info("{} = {}", name, value);
		return true;
	}

	bool ConsoleCommand(const RE::SCRIPT_PARAMETER*, RE::SCRIPT_FUNCTION::ScriptData* data, RE::TESObjectREFR*, RE::TESObjectREFR*, RE::Script*, RE::ScriptLocals*, double&, std::uint32_t&)
	{
		auto string = data->GetStringChunk();
		const auto name = string->GetString();
		const auto value = string->GetNext()->AsInteger()->GetInteger();
		const auto success = SetVariable(name.c_str(), value);
		if (auto console = RE::ConsoleLog::GetSingleton()) {
			if (success) console->Print("> set Settings::%s = %d", name.c_str(), value);
			else console->Print("> (Error) Settings::%s is not found.", name.c_str());
		}
		return true;
	}

	void RegisterConsole()
	{
		auto command = RE::SCRIPT_FUNCTION::LocateConsoleCommand("ToggleESRAM");
		if (!command) { logger::error("ToggleESRAM console command unavailable"); return; }
		auto replacement = *command;
		static RE::SCRIPT_PARAMETER params[]{ { "String", RE::SCRIPT_PARAM_TYPE::kChar, false }, { "Integer", RE::SCRIPT_PARAM_TYPE::kInt, false } };
		replacement.functionName = "SetLockOnVariable";
		replacement.shortName = "setlockonvar";
		replacement.helpString = "";
		replacement.referenceFunction = false;
		replacement.SetParameters(params);
		replacement.executeFunction = ConsoleCommand;
		replacement.conditionFunction = nullptr;
		replacement.editorFilter = false;
		replacement.invalidatesCellList = false;
		REL::safe_write(reinterpret_cast<std::uintptr_t>(command), &replacement, sizeof(replacement));
	}

	class HookCode : public Xbyak::CodeGenerator
	{
	public:
		HookCode(std::uintptr_t site, std::uintptr_t callback, int kind)
		{
			pushfq(); push(rax); push(rcx); push(rdx); push(r8); push(r9); push(r10); push(r11);
			sub(rsp, 0x80);
			for (int i = 0; i < 6; ++i) movdqu(ptr[rsp + 0x20 + i * 16], Xbyak::Xmm(i));
			if (kind == 1) mov(rcx, rax);
			mov(rax, callback); call(rax);
			for (int i = 0; i < 6; ++i) movdqu(Xbyak::Xmm(i), ptr[rsp + 0x20 + i * 16]);
			add(rsp, 0x80);
			pop(r11); pop(r10); pop(r9); pop(r8); pop(rdx); pop(rcx); pop(rax); popfq();
			if (kind == 0) {
				mov(rbx, rax); test(rax, rax);
				Xbyak::Label nonzero;
				jnz(nonzero);
				jmp(ptr[rip]); dq(site + 0x91);
				L(nonzero);
			} else if (kind == 2) {
				mov(ptr[rsp + 0x70], rsi);
			}
			jmp(ptr[rip]); dq(site + (kind == 2 ? 5 : kind == 1 ? 7 : 6));
		}
	};

	bool Install()
	{
		const auto camera = REL::RelocationID(39375, 40447).address() + REL::Relocate(0x435, 0x982);
		const auto setup = REL::RelocationID(35546, 36545).address() + REL::Relocate(0xD51, 0xD7F);
		const auto teardown = REL::RelocationID(41258, 42337).address() + 0x21;
		constexpr std::uint8_t cameraBytes[]{ 0x0F, 0x84, 0x8B, 0, 0, 0 };
		constexpr std::uint8_t teardownBytes[]{ 0x48, 0x89, 0x74, 0x24, 0x70 };
		const auto store = reinterpret_cast<const std::uint8_t*>(setup);
		const auto destination = setup + 7 + *reinterpret_cast<const std::int32_t*>(setup + 3);
		if (std::memcmp(reinterpret_cast<void*>(camera), cameraBytes, sizeof(cameraBytes)) != 0 ||
			std::memcmp(reinterpret_cast<void*>(teardown), teardownBytes, sizeof(teardownBytes)) != 0 ||
			store[0] != 0x48 || store[1] != 0x89 || store[2] != 0x05 || destination != REL::RelocationID(514706, 400864).address()) {
			logger::error("Hook bytes do not match this runtime; no SimpleLockOn hooks installed");
			return false;
		}
		if (!ES::InstallMainUpdate(DrainDeathClose)) return false;
		auto& trampoline = SKSE::GetTrampoline();
		const std::uintptr_t sites[]{ camera, setup, teardown };
		const std::uintptr_t callbacks[]{ reinterpret_cast<std::uintptr_t>(UpdateCamera), reinterpret_cast<std::uintptr_t>(Setup), reinterpret_cast<std::uintptr_t>(Teardown) };
		for (int i = 0; i < 3; ++i) {
			HookCode code(sites[i], callbacks[i], i);
			auto memory = trampoline.allocate(code.getSize());
			std::memcpy(memory, code.getCode(), code.getSize());
			if (i == 2) trampoline.write_branch<5>(sites[i], reinterpret_cast<std::uintptr_t>(memory));
			else trampoline.write_branch<6>(sites[i], reinterpret_cast<std::uintptr_t>(memory));
			if (i == 1) REL::safe_write(setup + 6, std::uint8_t{ 0x90 });
		}
		RegisterConsole();
		return true;
	}
}

SKSEPluginLoad(const SKSE::LoadInterface* skse)
{
	SKSE::Init(skse, { .trampoline = true, .trampolineSize = 2048 });
	ini = IniPath();
	hotkey = GetPrivateProfileIntW(L"Settings", L"uHotKey", 42, ini.c_str());
	onlyHostile = GetPrivateProfileIntW(L"Settings", L"bOnlyHostile", 1, ini.c_str()) != 0;
	excludeEssential = GetPrivateProfileIntW(L"Settings", L"bEssentialActor", 1, ini.c_str()) != 0;
	maxDistance = GetPrivateProfileIntW(L"Settings", L"uMaxDistance", 2048, ini.c_str());
	logger::info("uHotKey={} bOnlyHostile={} bEssentialActor={} uMaxDistance={}", hotkey, onlyHostile, excludeEssential, maxDistance);
	return Install();
}
