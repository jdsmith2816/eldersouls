#include <INIReader.h>

#include "SpeedState.h"
#include "MainThreadQueue.h"

#include <algorithm>
#include <chrono>
#include <cmath>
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

	struct HitSnapshot
	{
		Settings settings;
		bool playerCause;
		bool playerTarget;
		bool actorPair;
		bool power;
		bool bash;
		bool blocked;
		std::uint64_t epoch;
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
		if (end == text || !std::isfinite(value)) {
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

	constexpr std::array weaponSpeeds{ RE::ActorValue::kLeftWeaponSpeedMultiply, RE::ActorValue::kWeaponSpeedMult };

	HitStopSpeed::Speeds ReadSpeeds(RE::ActorValueOwner* a_owner)
	{
		return { a_owner->GetBaseActorValue(weaponSpeeds[0]), a_owner->GetBaseActorValue(weaponSpeeds[1]) };
	}

	void RestoreSpeeds(RE::ActorValueOwner* a_owner, const HitStopSpeed::Speeds& a_current, const HitStopSpeed::Speeds& a_restored)
	{
		for (std::size_t hand = 0; hand < weaponSpeeds.size(); ++hand) {
			if (a_current[hand] != a_restored[hand]) {
				a_owner->SetActorValue(weaponSpeeds[hand], a_restored[hand]);
			}
		}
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

		void HandleMessage(std::uint32_t a_type, bool a_loaded)
		{
			std::scoped_lock lock(workerMutex);
			++eventEpoch;
			hits.Discard();
			switch (a_type) {
			case SKSE::MessagingInterface::kSaveGame:
				Restore(state.Token());
				break;
			case SKSE::MessagingInterface::kPreLoadGame:
				Restore(state.Token());
				loading = true;
				break;
			case SKSE::MessagingInterface::kPostLoadGame:
				Restore(state.Token());
				if (a_loaded) {
					if (const auto player = RE::PlayerCharacter::GetSingleton()) {
						const auto owner = player->AsActorValueOwner();
						const auto current = ReadSpeeds(owner);
						RestoreSpeeds(owner, current, HitStopSpeed::RecoverSaved(current));
					}
				}
				loading = false;
				break;
			case SKSE::MessagingInterface::kNewGame:
				Restore(state.Token());
				loading = false;
				break;
			}
		}

		RE::BSEventNotifyControl ProcessEvent(const RE::TESHitEvent* a_event, RE::BSTEventSource<RE::TESHitEvent>*) override
		{
			constexpr auto next = RE::BSEventNotifyControl::kContinue;
			std::scoped_lock lock(workerMutex);
			if (loading || state.Active() || !a_event || !a_event->cause || !a_event->target || a_event->projectile != 0) {
				return next;
			}
			const bool playerCause = a_event->cause->GetFormID() == 0x14;
			const bool playerTarget = a_event->target->GetFormID() == 0x14;
			if (!playerCause && !playerTarget) return next;
			const auto source = RE::TESForm::LookupByID(a_event->source);
			if (!source) return next;
			if (const auto weapon = source->As<RE::TESObjectWEAP>(); weapon && static_cast<unsigned>(weapon->GetWeaponType()) >= 7) return next;
			hits.Push({ GetSettings(),
				playerCause,
				playerTarget,
				a_event->cause->As<RE::Actor>() && a_event->target->As<RE::Actor>(),
				a_event->flags.any(RE::TESHitEvent::Flag::kPowerAttack),
				a_event->flags.any(RE::TESHitEvent::Flag::kBashAttack),
				a_event->flags.any(RE::TESHitEvent::Flag::kHitBlocked),
				eventEpoch });
			return next;
		}

		RE::BSEventNotifyControl Handle(const HitSnapshot& event)
		{
			constexpr auto next = RE::BSEventNotifyControl::kContinue;
			if (loading || state.Active() || event.epoch != eventEpoch) return next;
			const auto& settings = event.settings;
			if (!settings.firstPerson) {
				const auto camera = RE::PlayerCamera::GetSingleton();
				if (!camera || !camera->currentState || camera->currentState->id == RE::CameraState::kFirstPerson) {
					return next;
				}
			}
			const bool power = event.power;
			if ((settings.targetPower.enabled || settings.targetNormal.enabled) && event.playerTarget) {
				const auto& shake = power ? settings.targetPower : settings.targetNormal;
				if (shake.enabled) {
					ShakeCamera(shake);
				}
				return next;
			}
			if (!event.playerCause) {
				return next;
			}
			const auto& shake = power ? settings.playerPower : settings.playerNormal;
			if (shake.enabled) {
				ShakeCamera(shake);
			}
			if (event.bash || (event.blocked && !power) || !event.actorPair) return next;
			const auto actor = RE::PlayerCharacter::GetSingleton();
			if (!actor) return next;
			const auto original = ReadSpeeds(actor->AsActorValueOwner());
			auto speed = power ? HitStopSpeed::power : HitStopSpeed::normal;
			SetSpeed(actor, speed);
			if (actor->AsActorValueOwner()->GetActorValue(RE::ActorValue::kWeaponSpeedMult) < 0.0f) {
				speed += 1.0f;
				SetSpeed(actor, speed);
			}
			const auto token = state.Begin(original, speed);
			const auto duration = std::chrono::milliseconds(power ? settings.powerTime : settings.normalTime);
			timer = Timer{ token, std::chrono::steady_clock::now() + duration };
			wake.notify_one();
			return next;
		}

		void Frame()
		{
			hits.Drain([this](const HitSnapshot& event) {
				std::scoped_lock lock(workerMutex);
				Handle(event);
			});
			restorations.Drain([this](std::uint64_t token) {
				std::scoped_lock lock(workerMutex);
				Restore(token);
			});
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

		void Restore(std::uint64_t a_token)
		{
			if (!state.IsCurrent(a_token)) {
				return;
			}
			if (const auto player = RE::PlayerCharacter::GetSingleton()) {
				const auto owner = player->AsActorValueOwner();
				const auto current = ReadSpeeds(owner);
				RestoreSpeeds(owner, current, state.Finish(a_token, current));
			} else {
				state.Finish(a_token, {});
			}
			timer.reset();
			wake.notify_one();
		}

		void Worker()
		{
			for (;;) {
				std::unique_lock lock(workerMutex);
				wake.wait(lock, [this] { return timer.has_value(); });
				const auto pending = *timer;
				if (wake.wait_until(lock, pending.deadline, [this, pending] {
						return !timer || timer->token != pending.token;
					})) {
					continue;
				}
				timer.reset();
				lock.unlock();
				restorations.Push(pending.token);
			}
		}

		Settings config;
		std::mutex settingsMutex;
		std::mutex workerMutex;
		struct Timer
		{
			std::uint64_t token;
			std::chrono::steady_clock::time_point deadline;
		};

		std::condition_variable wake;
		std::optional<Timer> timer;
		ES::MainThreadQueue<HitSnapshot> hits;
		std::uint64_t eventEpoch{};
		ES::MainThreadQueue<std::uint64_t> restorations;
		HitStopSpeed::State state;
		bool loading{};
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
		switch (a_message->type) {
		case SKSE::MessagingInterface::kDataLoaded:
			RE::ScriptEventSourceHolder::GetSingleton()->AddEventSink<RE::TESHitEvent>(&HitStop::GetSingleton());
			break;
		case SKSE::MessagingInterface::kSaveGame:
		case SKSE::MessagingInterface::kPreLoadGame:
		case SKSE::MessagingInterface::kPostLoadGame:
		case SKSE::MessagingInterface::kNewGame:
			HitStop::GetSingleton().HandleMessage(a_message->type, a_message->data != nullptr);
			break;
		}
	}
}

SKSEPluginLoad(const SKSE::LoadInterface* a_skse)
{
	SKSE::Init(a_skse, { .trampoline = true, .trampolineSize = 256 });
	if (!ES::InstallMainUpdate([] { HitStop::GetSingleton().Frame(); })) return false;
	SKSE::GetPapyrusInterface()->Register(RegisterPapyrus);
	SKSE::GetMessagingInterface()->RegisterListener(OnMessage);
	return true;
}
