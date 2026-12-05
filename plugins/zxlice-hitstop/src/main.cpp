#include <INIReader.h>

#include <algorithm>

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdlib>
#include <thread>

namespace
{
	struct Shake
	{
		bool enabled{};
		float duration{};
		float strength{};
	};

	struct Settings
	{
		int powerTime{ 145 };
		int normalTime{ 95 };
		bool firstPerson{};
		Shake playerPower;
		Shake playerNormal;
		Shake targetPower;
		Shake targetNormal;
	};

	int ReadTime(const INIReader& a_ini, const char* a_key, int a_default)
	{
		return static_cast<int>(std::clamp(a_ini.GetInteger("SlowTime", a_key, a_default), 0L, 400L));
	}

	float ReadFloat(const INIReader& a_ini, const char* a_section, const char* a_key, float a_default)
	{
		const auto textValue = a_ini.Get(a_section, a_key, "");
		const auto text = textValue.c_str();
		char* end{};
		auto value = std::strtof(text, &end);
		if (end == text) {
			value = a_default;
		}
		if (value < 0.0f) {
			value = 0.0f;
		} else if (value > 1.0f) {
			value = 1.0f;
		}
		return value;
	}

	bool ReadBool(const INIReader& a_ini, const char* a_section, const char* a_key)
	{
		return a_ini.GetBoolean(a_section, a_key, false);
	}

	Shake ReadShake(const INIReader& a_ini, const char* a_section, const char* a_enable,
		const char* a_duration, const char* a_strength, float a_default)
	{
		return { ReadBool(a_ini, a_section, a_enable),
			ReadFloat(a_ini, a_section, a_duration, a_default),
			ReadFloat(a_ini, a_section, a_strength, a_default) };
	}

	void ShakeCamera(const Shake& a_shake)
	{
		// Papyrus Game.ShakeCamera, not the three-argument RE::ShakeCamera.
		// Both wrappers use the player's position when source is null.
		using Function = void(RE::BSScript::IVirtualMachine*, std::uint32_t, RE::StaticFunctionTag*, RE::TESObjectREFR*, float, float);
		static REL::Relocation<Function> shake{ RELOCATION_ID(54861, 55494) };
		shake(RE::BSScript::Internal::VirtualMachine::GetSingleton(), 0, nullptr, nullptr, a_shake.strength, a_shake.duration);
	}

	void SetSpeed(RE::Actor* a_actor, float a_speed)
	{
		auto owner = a_actor->AsActorValueOwner();
		owner->SetActorValue(RE::ActorValue::kLeftWeaponSpeedMultiply, a_speed);
		owner->SetActorValue(RE::ActorValue::kWeaponSpeedMult, a_speed);
	}

	class HitStop final : public RE::BSTEventSink<RE::TESHitEvent>
	{
	public:
		static HitStop& GetSingleton()
		{
			// Never destroyed: the worker thread and the event sink live until process exit.
			static auto instance = new HitStop;
			return *instance;
		}

		bool Reload()
		{
			INIReader ini("./Data/SKSE/plugins/hitStop.ini");
			if (ini.ParseError() != 0) {
				logger::error("Can't load hitStop.ini");
				Log(GetSettings());
				return true;
			}
			Settings settings;
			settings.powerTime = ReadTime(ini, "iPowerAttack", 145);
			settings.normalTime = ReadTime(ini, "iNormalAttack", 95);
			settings.firstPerson = ReadBool(ini, "Camera", "bEnableIn1stPerson");
			settings.playerPower = ReadShake(ini, "PlayerCameraShake", "bEnablePlayerPowerAttack", "fPlayerPowShakeDuration", "fPlayerPowShakeStrength", 0.5f);
			settings.playerNormal = ReadShake(ini, "PlayerCameraShake", "bEnablePlayerNormalAttack", "fPlayerNrmShakeDuration", "fPlayerNrmShakeStrength", 0.2f);
			settings.targetPower = ReadShake(ini, "TargetCameraShake", "bEnableTargetPowerAttack", "fTargetPowShakeDuration", "fTargetPowShakeStrength", 0.4f);
			settings.targetNormal = ReadShake(ini, "TargetCameraShake", "bEnableTargetNormalAttack", "fTargetNrmShakeDuration", "fTargetNrmShakeStrength", 0.2f);
			{
				std::scoped_lock lock(settingsMutex);
				config = settings;
			}
			Log(settings);
			return true;
		}

		RE::BSEventNotifyControl ProcessEvent(const RE::TESHitEvent* a_event, RE::BSTEventSource<RE::TESHitEvent>*) override
		{
			constexpr auto next = RE::BSEventNotifyControl::kContinue;
			if (active.load() || !a_event || !a_event->cause || !a_event->target || a_event->projectile != 0) {
				return next;
			}
			const auto settings = GetSettings();
			if (!settings.firstPerson) {
				const auto camera = RE::PlayerCamera::GetSingleton();
				if (!camera || !camera->currentState || camera->currentState->id == RE::CameraState::kFirstPerson) {
					return next;
				}
			}
			const auto source = RE::TESForm::LookupByID(a_event->source);
			if (!source) {
				return next;
			}
			if (const auto weapon = source->As<RE::TESObjectWEAP>(); weapon && static_cast<unsigned>(weapon->GetWeaponType()) >= 7) {
				return next;
			}
			const bool power = a_event->flags.any(RE::TESHitEvent::Flag::kPowerAttack);
			if ((settings.targetPower.enabled || settings.targetNormal.enabled) && a_event->target->GetFormID() == 0x14) {
				const auto& shake = power ? settings.targetPower : settings.targetNormal;
				if (shake.enabled) {
					ShakeCamera(shake);
				}
				return next;
			}
			if (a_event->cause->GetFormID() != 0x14) {
				return next;
			}
			const auto& shake = power ? settings.playerPower : settings.playerNormal;
			if (shake.enabled) {
				ShakeCamera(shake);
			}
			if (a_event->flags.any(RE::TESHitEvent::Flag::kBashAttack) ||
				(a_event->flags.any(RE::TESHitEvent::Flag::kHitBlocked) && !power)) {
				return next;
			}
			const auto actor = a_event->cause->As<RE::Actor>();
			if (!actor || !a_event->target->As<RE::Actor>()) {
				return next;
			}
			auto speed = power ? -0.9f : -0.85f;
			SetSpeed(actor, speed);
			if (actor->AsActorValueOwner()->GetActorValue(RE::ActorValue::kWeaponSpeedMult) < 0.0f) {
				speed += 1.0f;
				SetSpeed(actor, speed);
			}
			{
				std::scoped_lock lock(workerMutex);
				attacker = actor;
				powerHit = power;
				active.store(true);
			}
			wake.notify_one();
			return next;
		}

	private:
		HitStop()
		{
			std::thread([this] { Worker(); }).detach();
			Reload();
		}

		Settings GetSettings()
		{
			std::scoped_lock lock(settingsMutex);
			return config;
		}

		static void Log(const Settings& a_settings)
		{
			logger::info("SlowTime: iPowerAttack={}, iNormalAttack={}; Camera: bEnableIn1stPerson={}", a_settings.powerTime, a_settings.normalTime, a_settings.firstPerson);
			const auto logShake = [](const char* a_name, const Shake& a_shake) {
				logger::info("{}: enabled={}, duration={}, strength={}", a_name, a_shake.enabled, a_shake.duration, a_shake.strength);
			};
			logShake("PlayerCameraShake power", a_settings.playerPower);
			logShake("PlayerCameraShake normal", a_settings.playerNormal);
			logShake("TargetCameraShake power", a_settings.targetPower);
			logShake("TargetCameraShake normal", a_settings.targetNormal);
		}

		void Worker()
		{
			for (;;) {
				std::unique_lock lock(workerMutex);
				wake.wait(lock, [this] { return active.load(); });
				const auto settings = GetSettings();
				const auto duration = std::chrono::milliseconds(powerHit ? settings.powerTime : settings.normalTime);
				const auto deadline = std::chrono::steady_clock::now() + duration;
				std::this_thread::sleep_until(deadline);
				SetSpeed(attacker, 0.0f);
				active.store(false);
			}
		}

		Settings config;
		std::mutex settingsMutex;
		std::mutex workerMutex;
		std::condition_variable wake;
		std::atomic_bool active{};
		RE::Actor* attacker{};
		bool powerHit{};
	};

	bool ReadIni(RE::StaticFunctionTag*)
	{
		return HitStop::GetSingleton().Reload();
	}

	bool RegisterPapyrus(RE::BSScript::IVirtualMachine* a_vm)
	{
		a_vm->RegisterFunction("ReadIni", "zxlice_update_hitstop", ReadIni);
		return true;
	}

	void OnMessage(SKSE::MessagingInterface::Message* a_message)
	{
		if (a_message->type == SKSE::MessagingInterface::kDataLoaded) {
			RE::ScriptEventSourceHolder::GetSingleton()->AddEventSink<RE::TESHitEvent>(&HitStop::GetSingleton());
		}
	}
}

SKSEPluginLoad(const SKSE::LoadInterface* a_skse)
{
	SKSE::Init(a_skse);
	SKSE::GetPapyrusInterface()->Register(RegisterPapyrus);
	SKSE::GetMessagingInterface()->RegisterListener(OnMessage);
	return true;
}
