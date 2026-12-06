#include "GhostState.h"
#include "MainThreadQueue.h"
#include <atomic>
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cctype>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <share.h>

namespace
{
	using Clock = std::chrono::system_clock;
	using Time = Clock::time_point;
	auto Milliseconds(Time from, Time now) { return std::chrono::duration_cast<std::chrono::milliseconds>(now - from).count(); }

	std::string Lower(std::string value)
	{
		for (auto& c : value) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
		return value;
	}

	// Follows inih's INIReader rules so existing conf.ini files read the same: keys are case-insensitive,
	// repeated keys join with newlines, indented lines continue the previous value, and any syntax
	// error rejects the whole file.
	class Ini
	{
	public:
		bool Load()
		{
			FILE* file = _fsopen("./Data/SKSE/plugins/conf.ini", "r", _SH_DENYNO);
			if (!file) return false;
			char line[200];
			std::string section, previous;
			bool valid = true;
			bool first = true;
			while (std::fgets(line, sizeof(line), file)) {
				char* start = line;
				if (first && std::string_view(start).starts_with("\xEF\xBB\xBF")) start += 3;
				first = false;
				auto end = start + std::strlen(start);
				while (end > start && std::isspace(static_cast<unsigned char>(end[-1]))) *--end = 0;
				char* content = start;
				while (std::isspace(static_cast<unsigned char>(*content))) ++content;
				if (*content == ';' || *content == '#' || !*content) continue;
				if (content > start && !previous.empty()) {
					for (char* p = content; *p; ++p) {
						if (*p == ';' && p > content && std::isspace(static_cast<unsigned char>(p[-1]))) { *p = 0; break; }
					}
					end = content + std::strlen(content);
					while (end > content && std::isspace(static_cast<unsigned char>(end[-1]))) *--end = 0;
					auto& value = values[Lower(section + "=" + previous)];
					if (!value.empty()) value += '\n';
					value += content;
					continue;
				}
				if (*content == '[') {
					char* close = content + 1;
					while (*close && *close != ']' && !(*close == ';' && close > content + 1 && std::isspace(static_cast<unsigned char>(close[-1])))) ++close;
					if (*close != ']') { valid = false; continue; }
					*close = 0;
					section = std::string(content + 1).substr(0, 49);
					previous.clear();
					continue;
				}
				char* split = content;
				while (*split && *split != '=' && *split != ':' && !(*split == ';' && split > content && std::isspace(static_cast<unsigned char>(split[-1])))) ++split;
				if (*split != '=' && *split != ':') { valid = false; continue; }
				*split++ = 0;
				end = content + std::strlen(content);
				while (end > content && std::isspace(static_cast<unsigned char>(end[-1]))) *--end = 0;
				previous = std::string(content).substr(0, 49);
				while (std::isspace(static_cast<unsigned char>(*split))) ++split;
				for (char* p = split; *p; ++p) {
					if (*p == ';' && p > split && std::isspace(static_cast<unsigned char>(p[-1]))) { *p = 0; break; }
				}
				end = split + std::strlen(split);
				while (end > split && std::isspace(static_cast<unsigned char>(end[-1]))) *--end = 0;
				auto& value = values[Lower(section + "=" + content)];
				if (!value.empty()) value += '\n';
				value += split;
			}
			std::fclose(file);
			return valid;
		}
		std::string Get(const char* section, const char* key, std::string fallback) const
		{
			auto it = values.find(Lower(std::string(section) + "=" + key));
			return it == values.end() ? fallback : it->second;
		}
		bool Bool(const char* section, const char* key, bool fallback) const
		{
			auto value = Lower(Get(section, key, ""));
			if (value == "true" || value == "yes" || value == "on" || value == "1") return true;
			if (value == "false" || value == "no" || value == "off" || value == "0") return false;
			return fallback;
		}
		long Int(const char* section, const char* key, long fallback) const
		{
			auto value = Get(section, key, ""); char* end{};
			auto result = std::strtol(value.c_str(), &end, 0);
			return end == value.c_str() ? fallback : result;
		}
		float Float(const char* section, const char* key, float fallback, float maximum) const
		{
			auto value = Get(section, key, ""); char* end{};
			auto result = std::strtof(value.c_str(), &end);
			if (end == value.c_str()) result = fallback;
			return std::min(result >= 0 ? result : 0.0F, maximum);
		}
	private:
		std::map<std::string, std::string> values;
	};

	struct Settings
	{
		bool debug{}, followers{}, backstab{true}, parry{true}, power{}, camera{true}, notifications{true};
		long failed{2000}, timed{800}, levelBound{20};
		float growth{0.02F}, stamina{40};
		std::array<float, 6> rear{}, execution{};
		std::array<std::string, 4> messages{ "\xD5\xD0\xBC\xDC\xB3\xC9\xB9\xA6", "\xB1\xB3\xB4\xCC", "\xBA\xF3\xB1\xB3\xB9\xA5\xBB\xF7", "\xB4\xA6\xBE\xF6" };
		void Load()
		{
			Ini ini;
			if (ini.Load()) {
				debug = ini.Bool("Debug", "bEnableDebug", false);
				followers = ini.Bool("Ignore", "bEnableOnFollower", false);
				backstab = ini.Bool("Ignore", "bEnableBackStab", true);
				parry = ini.Bool("Ignore", "bEnableParry", true);
				failed = std::clamp(ini.Int("Parry", "iFailedCoolDown", 2000), 200L, 8000L);
				timed = std::clamp(ini.Int("Parry", "iTimedBash", 350), 200L, 2000L);
				levelBound = std::clamp(ini.Int("Parry", "iParryHigherLevelBound", 20), 0L, 100L);
				power = ini.Bool("Parry", "bAllowParryPowerAttack", false);
				camera = ini.Bool("Parry", "bAllowCameraShake", true);
				notifications = ini.Bool("Notification", "bEnable", true);
				constexpr const char* names[]{ "onParry", "onBackStab", "onBackAttack", "onExecution" };
				for (std::size_t i = 0; i < messages.size(); ++i) messages[i] = ini.Get("Notification", names[i], messages[i]);
				constexpr const char* keys[]{ "fOneHandSword", "fOneHandDagger", "fOneHandAxe", "fOneHandMace", "fTwoHandSword", "fTwoHandAxe" };
				constexpr float rearDefault[]{ 3, 7, 2.5F, 2.5F, 2, 2 };
				constexpr float executionDefault[]{ 3, 3, 3.5F, 3.5F, 4, 4 };
				for (std::size_t i = 0; i < rear.size(); ++i) {
					rear[i] = ini.Float("BackStabDamage", keys[i], rearDefault[i], 10);
					execution[i] = ini.Float("ParryDamage", keys[i], executionDefault[i], 10);
				}
				growth = ini.Float("Misc", "fGrowthFactor", 0.02F, 0.1F);
				stamina = ini.Float("Misc", "fStaminaCost", 40, 80);
			} else logger::error("conf.ini failed to parse/open; keeping the initial defaults (zero damage multipliers).");
			spdlog::set_level(debug ? spdlog::level::debug : spdlog::level::info);
			spdlog::flush_on(debug ? spdlog::level::debug : spdlog::level::info);
			logger::info("debug={} followers={} backstab={} parry={} failed={}ms timed={}ms levelBound={} power={} camera={} notifications={} growth={} stamina={}", debug, followers, backstab, parry, failed, timed, levelBound, power, camera, notifications, growth, stamina);
			for (std::size_t i = 0; i < rear.size(); ++i) logger::info("weapon {}: BackStabDamage={} ParryDamage={}", i + 1, rear[i], execution[i]);
			for (std::size_t i = 0; i < messages.size(); ++i) logger::info("notification {}: {}", i, messages[i]);
		}
	} settings;

	RE::PlayerCharacter* player{};
	RE::BGSSoundDescriptorForm* sound{};
	RE::SpellItem* protect{};
	RE::SpellItem* damageSpell{};

	namespace Native
	{
		using VM = RE::BSScript::IVirtualMachine;
		void Cast(RE::SpellItem* spell, RE::TESObjectREFR* source, RE::TESObjectREFR* target)
		{
			if (!spell || !source) return;
			using Fn = bool(VM*, std::uint32_t, RE::SpellItem*, RE::TESObjectREFR*, RE::TESObjectREFR*);
			static REL::Relocation<Fn> fn{ RELOCATION_ID(55149, 55747) };
			fn(RE::BSScript::Internal::VirtualMachine::GetSingleton(), 0, spell, source, target);
		}
		void Shake(float strength, float duration)
		{
			if (!settings.camera) return;
			using Fn = void(VM*, std::uint32_t, RE::StaticFunctionTag*, RE::TESObjectREFR*, float, float);
			static REL::Relocation<Fn> fn{ RELOCATION_ID(54861, 55494) };
			fn(RE::BSScript::Internal::VirtualMachine::GetSingleton(), 0, nullptr, nullptr, strength, duration);
		}
		void Push(RE::Actor* target, float force)
		{
			if (!player || !target) return;
			const auto process = target->GetActorRuntimeData().currentProcess;
			if (!process || !process->InHighProcess()) return;
			using Fn = void(VM*, std::uint32_t, RE::TESObjectREFR*, RE::Actor*, float);
			static REL::Relocation<Fn> fn{ RELOCATION_ID(55682, 56213) };
			fn(RE::BSScript::Internal::VirtualMachine::GetSingleton(), 0, player, target, force);
		}
		void Damage(RE::Actor* actor, const char* value, float amount)
		{
			if (!actor) return;
			using Fn = void(VM*, std::uint32_t, RE::Actor*, const RE::BSFixedString*, float);
			static REL::Relocation<Fn> fn{ RELOCATION_ID(53860, 54660) };
			const RE::BSFixedString name(value);
			fn(RE::BSScript::Internal::VirtualMachine::GetSingleton(), 0, actor, &name, amount);
		}
		RE::Actor* Find(float offset, float radius)
		{
			using Fn = RE::Actor*(VM*, std::uint32_t, RE::StaticFunctionTag*, float, float, float, float);
			static REL::Relocation<Fn> fn{ RELOCATION_ID(54829, 55462) };
			auto p = player->GetPosition(); auto yaw = player->GetAngleZ();
			auto result = fn(RE::BSScript::Internal::VirtualMachine::GetSingleton(), 0, nullptr, p.x + std::sin(yaw) * offset, p.y + std::cos(yaw) * offset, p.z, radius);
			return result && result->Is(RE::FormType::ActorCharacter) ? result : nullptr;
		}
		float Distance(RE::Actor* target)
		{
			using Fn = float(VM*, std::uint32_t, RE::TESObjectREFR*, RE::TESObjectREFR*);
			static REL::Relocation<Fn> fn{ RELOCATION_ID(55641, 56170) };
			return fn(RE::BSScript::Internal::VirtualMachine::GetSingleton(), 0, player, target);
		}
		bool Condition(RE::Actor* actor, bool powerAttack)
		{
			using Fn = void(RE::TESObjectREFR*, void*, void*, double*);
			static REL::Relocation<Fn> attack{ RELOCATION_ID(21282, 21741) };
			static REL::Relocation<Fn> power{ RELOCATION_ID(21283, 21742) };
			double result{};
			(powerAttack ? power : attack)(actor, nullptr, nullptr, &result);
			return std::abs(result) >= 0.000001;
		}
		void Ghost(bool value)
		{
			using Fn = void(RE::Actor*, bool);
			static REL::Relocation<Fn> fn{ RELOCATION_ID(36287, 37276) };
			fn(player, value);
		}
	}

	bool GraphBool(RE::Actor* actor, const char* name)
	{
		bool result{}; actor->GetGraphVariableBool(RE::BSFixedString(name), result); return result;
	}
	BackstabGhost::State ghost;
	std::atomic_bool acceptEvents{};
	std::atomic_uint64_t eventEpoch{};
	bool sinksRegistered{};
	struct EventSnapshot
	{
		std::string tag;
		Time emitted;
		bool killMove;
		std::uint64_t epoch;
	};
	enum class Sink { backstab, parry };
	struct QueuedEvent
	{
		Sink sink;
		EventSnapshot event;
	};
	ES::MainThreadQueue<QueuedEvent> eventQueue;
	std::optional<std::uint64_t> resumeGhost;
	void ApplyGhost(std::optional<bool> value)
	{
		if (value && player) Native::Ghost(*value);
	}
	void SyncGhost(bool active)
	{
		ApplyGhost(ghost.Sync(active, player->IsGhost()));
	}
	void QueueEvent(Sink sink, const RE::BSAnimationGraphEvent& event)
	{
		const auto epoch = eventEpoch.load();
		if (!acceptEvents || event.holder != RE::PlayerCharacter::GetSingleton()) return;
		auto holder = static_cast<RE::Actor*>(event.holder);
		EventSnapshot snapshot{ event.tag.c_str(), Clock::now(), GraphBool(holder, "zxl_InKillMove"), epoch };
		eventQueue.Push({ sink, std::move(snapshot) });
	}
	void Notify(RE::Actor* actor, const char* tag) { actor->NotifyAnimationGraph(RE::BSFixedString(tag)); }
	void Message(std::size_t index) { if (settings.notifications) RE::SendHUDMessage::ShowHUDMessage(settings.messages[index].c_str(), nullptr, true); }
	void Sound(bool rear)
	{
		if (!sound) return;
		RE::BSSoundHandle handle;
		auto descriptor = rear ? static_cast<RE::BSISoundDescriptor*>(sound->soundDescriptor) : static_cast<RE::BSISoundDescriptor*>(sound);
		auto audio = RE::BSAudioManager::GetSingleton();
		if (audio && descriptor && audio->GetSoundHandle(handle, descriptor, 0x1A)) handle.Play();
	}
	void Stagger(RE::Actor* target, float direction, bool directionFirst = false)
	{
		if (directionFirst) target->SetGraphVariableFloat("staggerDirection", direction);
		target->SetGraphVariableFloat("staggerMagnitude", 1.0F);
		if (!directionFirst) target->SetGraphVariableFloat("staggerDirection", direction);
		Notify(target, "staggerStart");
	}
	bool NoKnockdown(RE::Actor* target)
	{
		auto base = target->GetActorBase();
		return base && base->race && base->race->data.flags.any(RE::RACE_DATA::Flag::kNoKnockdowns);
	}
	RE::TESObjectWEAP* Weapon(RE::Actor* actor)
	{
		auto object = actor->GetEquippedObject(false); return object ? object->As<RE::TESObjectWEAP>() : nullptr;
	}
	unsigned Type(RE::TESObjectWEAP* weapon) { return weapon ? static_cast<unsigned>(weapon->GetWeaponType()) : 0; }
	int Category(RE::Actor* actor)
	{
		RE::BSTSmartPointer<RE::BSAnimationGraphManager> manager;
		if (!actor->GetAnimationGraphManager(manager) || !manager || manager->graphs.empty() || !manager->graphs[0]) return -1;
		auto name = Lower(manager->graphs[0]->projectName.c_str());
		if (name == "defaultmale" || name == "defaultfemale") return 0;
		if (name == "draugrproject" || name == "draugrskeletonproject") return 1;
		return name == "falmerproject" ? 2 : -1;
	}

	struct MoveManager
	{
		RE::TESObjectWEAP* weapon{};
		int category{-1};
		std::uint16_t hits{};
		bool finalHit{};
		float force{3.5F};
		bool Eligible(RE::Actor* target, bool execution)
		{
			category = Category(target);
			return category >= 0 && (execution || category == 0);
		}
		bool Select(RE::Actor* target, bool execution)
		{
			weapon = Weapon(player);
			if (!weapon) return false;
			category = -1; force = 3.5F;
			if (!Eligible(target, execution)) return false;
			hits = 0;
			const auto type = Type(weapon);
			const char* event = nullptr;
			if (!execution) {
				if (type == 1 || type == 2) event = "BackStab";
				else if (type == 3 || type == 4) return false;
				else if (type == 5) event = "BackStab2hm";
				else if (type == 6) event = "BackHack";
			} else if (type >= 1 && type <= 6) {
				if (category == 0) event = type <= 4 ? "Execution1hm" : "Execution2hm";
				else if (category == 1) { event = "ExecutionDraugr"; force = 0.5F; }
				else { event = type <= 4 ? "ExecutionFalmer1hm" : "ExecutionFalmer2hm"; if (type <= 4) force = 0; }
			}
			if (event) {
				Notify(player, ("pa_"s + event).c_str());
				Notify(target, event);
			}
			Native::Cast(protect, target, nullptr);
			return true;
		}
		void Damage(RE::Actor* target, bool execution)
		{
			const auto health = target->AsActorValueOwner()->GetActorValue(RE::ActorValue::kHealth);
			float extra{};
			if (weapon) {
				auto type = Type(weapon);
				unsigned base = weapon->GetAttackDamage() + weapon->criticalData.damage;
				++hits; finalHit = true;
				if (execution && (category == 0 || category == 2) && (type == 5 || type == 6)) { base >>= 1; finalHit = hits == 2; }
				if (type >= 1 && type <= 6) {
					auto skill = player->AsActorValueOwner()->GetActorValue(type <= 4 ? RE::ActorValue::kOneHanded : RE::ActorValue::kTwoHanded);
					const float growth = 1 + skill * settings.growth;
					const float scaled = static_cast<float>(base) * (execution ? settings.execution : settings.rear)[type - 1];
					extra = static_cast<float>(static_cast<double>(growth) * static_cast<double>(scaled));
				}
			}
			if (!(extra >= health)) Native::Damage(target, "Health", extra);
			else { Native::Damage(target, "Health", health - 2); Native::Cast(damageSpell, player, target); }
			Native::Damage(player, "Stamina", settings.stamina);
		}
	} moves;

	float RelativeAngle(RE::Actor* target)
	{
		auto delta = target->GetPosition() - player->GetPosition(); auto yaw = player->GetAngleZ();
		return std::atan2(std::cos(yaw) * delta.x - std::sin(yaw) * delta.y, std::cos(yaw) * delta.y + std::sin(yaw) * delta.x) * 57.2958259583F;
	}
	float FacingDot(RE::Actor* target)
	{
		const auto sx = std::sin(player->GetAngleZ()), cy = std::cos(player->GetAngleZ());
		const auto tx = std::sin(target->GetAngleZ()), ty = std::cos(target->GetAngleZ());
		return (sx * tx + cy * ty) / (std::sqrt(sx * sx + cy * cy) * std::sqrt(tx * tx + ty * ty));
	}
	bool TargetCone(RE::Actor* target)
	{
		auto delta = player->GetPosition() - target->GetPosition();
		auto length = std::sqrt(delta.x * delta.x + delta.y * delta.y + delta.z * delta.z);
		const auto sx = std::sin(target->GetAngleZ()), cy = std::cos(target->GetAngleZ());
		return static_cast<double>((sx * delta.x + cy * delta.y) / (std::sqrt(sx * sx + cy * cy) * length)) >= 0.906;
	}
	bool Position(RE::Actor* target)
	{
		if (!target) return false;
		auto angle = RelativeAngle(target);
		return angle >= -45 && angle <= 35 && TargetCone(target) && FacingDot(target) < -0.75F && Native::Distance(target) < 145;
	}
	bool Rear(RE::Actor* target)
	{
		if (!target) return false;
		auto state = player->AsActorState();
		if (state->IsSneaking() && !state->IsSwimming()) {
			if (player->GetActorRuntimeData().boolFlags.any(RE::Actor::BOOL_FLAGS::kIsAMount) || !player->extraList.HasType(RE::ExtraDataType::kInteraction)) return false;
		}
		if (GraphBool(target, "zxl_GetUpFromRagdoll")) return false;
		const auto cross = std::cos(target->GetAngleZ()) * std::sin(player->GetAngleZ()) - std::sin(target->GetAngleZ()) * std::cos(player->GetAngleZ());
		if (!(static_cast<double>(FacingDot(target)) > (cross >= 0 ? 0.917 : 0.935))) return false;
		auto angle = RelativeAngle(target);
		return angle >= -38 && angle <= 45 && !target->IsDead(true) && Native::Distance(target) < 88 && std::abs(player->GetPositionZ() - target->GetPositionZ()) < 32;
	}
	bool Attacking(RE::Actor* target)
	{
		if (!target || !target->GetActorRuntimeData().currentProcess) return false;
		auto type = Type(Weapon(target));
		if (type >= 1 && type <= 6) {
			const auto state = target->AsActorState()->GetAttackState();
			const bool power = Native::Condition(target, true);
			if (state == RE::ATTACK_STATE_ENUM::kBash || (!settings.power && power)) return false;
			if (static_cast<int>(target->GetLevel()) - static_cast<int>(player->GetLevel()) >= settings.levelBound) return state == RE::ATTACK_STATE_ENUM::kSwing;
			return Native::Condition(target, false) || power;
		}
		return (type == 7 || type == 9) && (Native::Condition(target, false) || Native::Condition(target, true));
	}
	bool Tag(std::string_view incoming, std::string_view expected)
	{
		return incoming.size() == expected.size() && _strnicmp(incoming.data(), expected.data(), expected.size()) == 0;
	}

	struct Backstab final : RE::BSTEventSink<RE::BSAnimationGraphEvent>
	{
		RE::ActorHandle target;
		bool active{}, backAttack{};
		Time lastHit{Clock::now()};
		void Reset() { target.reset(); active = backAttack = false; }
		RE::BSEventNotifyControl ProcessEvent(const RE::BSAnimationGraphEvent* event, RE::BSTEventSource<RE::BSAnimationGraphEvent>*) override
		{
			if (event) QueueEvent(Sink::backstab, *event);
			return RE::BSEventNotifyControl::kContinue;
		}
		RE::BSEventNotifyControl Handle(const EventSnapshot& event)
		{
			SyncGhost(event.killMove); const std::string_view tag = event.tag.c_str();
			if (Tag(tag, "PowerAttack_Start_End")) {
				auto found = Native::Find(60, 55); if (!found) found = Native::Find(90, 85);
				if (!Rear(found)) return RE::BSEventNotifyControl::kContinue;
				target = found->GetHandle();
				if ((!protect->effects.empty() && found->AsMagicTarget()->HasMagicEffect(protect->effects[0]->baseEffect)) || (!settings.followers && found->IsPlayerTeammate())) return RE::BSEventNotifyControl::kContinue;
				if (moves.Select(found, false)) { Message(1); backAttack = false; active = true; }
				else if (std::chrono::duration_cast<std::chrono::seconds>(event.emitted - lastHit).count() > 3) {
					Message(2); backAttack = true;
					auto type = Type(moves.weapon);
					if (type == 5 || type == 6) Notify(player, "pa_BackAttack2hm");
					else if (type >= 1 && type <= 4) Notify(player, "pa_BackAttack");
					active = true;
				}
			} else if (active) {
				const auto actor = target.get();
				if (Tag(tag, "HitFrame")) {
					lastHit = event.emitted;
					if (backAttack) {
						if (sound && actor) { Sound(true); Stagger(actor.get(), 0.4F); moves.Damage(actor.get(), false); active = backAttack = false; }
					} else if (actor && event.killMove) {
						Native::Shake(0.9F, 0.3F); moves.Damage(actor.get(), false);
						if (NoKnockdown(actor.get()) && moves.finalHit) { Notify(actor.get(), "zxlPairEnd"); Stagger(actor.get(), 0.4F); active = false; }
					}
				} else if (Tag(tag, "zxlPushAway")) { if (actor && !NoKnockdown(actor.get())) Native::Push(actor.get(), -0.5F); }
				else if (Tag(tag, "RollWinStart") || Tag(tag, "zxlPairEnd")) active = false;
			}
			return RE::BSEventNotifyControl::kContinue;
		}
	};

	struct Parry final : RE::BSTEventSink<RE::BSAnimationGraphEvent>
	{
		RE::ActorHandle target;
		bool armed{}, pending{}, ready{}, executing{}, previousSuccess{};
		Time lastBlock{Clock::now()}, pendingStart{}, success{};
		void Reset() { target.reset(); armed = pending = ready = executing = previousSuccess = false; }
		RE::BSEventNotifyControl ProcessEvent(const RE::BSAnimationGraphEvent* event, RE::BSTEventSource<RE::BSAnimationGraphEvent>*) override
		{
			if (event) QueueEvent(Sink::parry, *event);
			return RE::BSEventNotifyControl::kContinue;
		}
		RE::BSEventNotifyControl Handle(const EventSnapshot& event)
		{
			SyncGhost(event.killMove); const std::string_view tag = event.tag.c_str();
			if (Tag(tag, "SoundPlay.NPCHumanCombatShieldBlock")) {
				if (!previousSuccess && Milliseconds(lastBlock, event.emitted) <= settings.failed) { armed = false; return RE::BSEventNotifyControl::kContinue; }
				lastBlock = event.emitted; armed = true; pending = ready = executing = previousSuccess = false;
				return RE::BSEventNotifyControl::kContinue;
			}
			if (armed && (Tag(tag, "SoundPlay.NPCHumanCombatShieldBash") || Tag(tag, "preHitFrame"))) {
				armed = false;
				if (Milliseconds(lastBlock, event.emitted) > settings.timed) return RE::BSEventNotifyControl::kContinue;
				auto found = Native::Find(80, 75);
				if (!found || found->IsDead(true)) return RE::BSEventNotifyControl::kContinue;
				target = found->GetHandle();
				if ((!settings.followers && found->IsPlayerTeammate()) || !moves.Eligible(found, true) || !Attacking(found)) return RE::BSEventNotifyControl::kContinue;
				pending = true; pendingStart = event.emitted;
			}
			const auto actor = pending || ready || executing ? target.get() : RE::NiPointer<RE::Actor>{};
			if (pending && (tag == "bashStop" || tag == "bashExit" || tag == "HitFrame" || tag == "InitialWinBegin" || tag == "InitialWinEnd")) {
				if (Tag(tag, "HitFrame")) pending = false;
				if (!actor) { pending = false; return RE::BSEventNotifyControl::kContinue; }
				if (actor->AsActorState()->GetAttackState() == RE::ATTACK_STATE_ENUM::kHit && TargetCone(actor.get())) Notify(player, "wardBreak");
				if (Attacking(actor.get()) && Position(actor.get())) {
					Message(0); success = event.emitted; Native::Shake(1, 0.8F); Notify(actor.get(), "parry_BleedOutStart"); Sound(false);
					previousSuccess = true; pending = false; ready = true;
					return RE::BSEventNotifyControl::kContinue;
				}
			}
			if (ready && Tag(tag, "PowerAttack_Start_End")) {
				if (Milliseconds(success, event.emitted) > 2500) { ready = false; return RE::BSEventNotifyControl::kContinue; }
				if (actor && !actor->IsDead(true) && Position(actor.get())) {
					Message(3); moves.Select(actor.get(), true); ready = false; executing = true;
					logger::debug("STATE: To Execution State");
					return RE::BSEventNotifyControl::kContinue;
				}
			}
			if (executing) {
				if (Tag(tag, "HitFrame") && actor && event.killMove) {
					moves.Damage(actor.get(), true);
					if (NoKnockdown(actor.get()) && moves.finalHit) { Notify(actor.get(), "zxlPairEnd"); Stagger(actor.get(), 0.9F, true); executing = false; }
					Native::Shake(0.9F, 0.3F);
				} else if (Tag(tag, "zxlPushAway")) {
					if (actor && !NoKnockdown(actor.get())) Native::Push(actor.get(), moves.force);
					executing = false;
				}
			}
			return RE::BSEventNotifyControl::kContinue;
		}
	};

	Backstab backstab;
	Parry parry;
	void Frame()
	{
		eventQueue.Drain([](const QueuedEvent& queued) {
			if (!acceptEvents || queued.event.epoch != eventEpoch.load()) return;
			switch (queued.sink) {
			case Sink::backstab: backstab.Handle(queued.event); break;
			case Sink::parry: parry.Handle(queued.event); break;
			}
		});
		if (const auto epoch = std::exchange(resumeGhost, std::nullopt)) {
			if (acceptEvents && *epoch == eventEpoch.load() && player) SyncGhost(GraphBool(player, "zxl_InKillMove"));
		}
	}

	void ResetSession(bool restore)
	{
		acceptEvents = false;
		resumeGhost.reset();
		++eventEpoch;
		eventQueue.Discard();
		auto previous = ghost.Reset();
		if (restore) ApplyGhost(previous);
		backstab.Reset();
		parry.Reset();
		moves = {};
	}
	struct MainMenu final : RE::BSTEventSink<RE::MenuOpenCloseEvent>
	{
		RE::BSEventNotifyControl ProcessEvent(const RE::MenuOpenCloseEvent* event, RE::BSTEventSource<RE::MenuOpenCloseEvent>*) override
		{
			if (event && event->opening && event->menuName == RE::MainMenu::MENU_NAME) {
				ResetSession(true);
				sinksRegistered = false;
			}
			return RE::BSEventNotifyControl::kContinue;
		}
	};

	struct LoadGame final : RE::BSTEventSink<RE::TESLoadGameEvent>
	{
		RE::BSEventNotifyControl ProcessEvent(const RE::TESLoadGameEvent*, RE::BSTEventSource<RE::TESLoadGameEvent>*) override
		{
			ResetSession(false);
			sinksRegistered = false;
			player = RE::PlayerCharacter::GetSingleton();
			auto data = RE::TESDataHandler::GetSingleton();
			sound = data->LookupForm<RE::BGSSoundDescriptorForm>(0xC06CE, "Skyrim.esm");
			protect = data->LookupForm<RE::SpellItem>(0x803, "zxlice backstab and parry.esp");
			damageSpell = data->LookupForm<RE::SpellItem>(0x805, "zxlice backstab and parry.esp");
			if (!player) logger::critical("Player actor is absent; sinks not registered.");
			else if (!sound) logger::critical("UISneakAttack SoundRecord is absent; sinks not registered.");
			else if (!protect) logger::critical("Protect Spell is absent; sinks not registered.");
			else if (!damageSpell) logger::critical("Damage Spell is absent; sinks not registered.");
			else {
				RE::BSTSmartPointer<RE::BSAnimationGraphManager> manager;
				if (player->GetAnimationGraphManager(manager) && manager && !manager->graphs.empty() && manager->graphs[0]) {
					auto source = static_cast<RE::BSTEventSource<RE::BSAnimationGraphEvent>*>(manager->graphs[0].get());
					if (settings.backstab) source->AddEventSink(&backstab);
					if (settings.parry) source->AddEventSink(&parry);
					logger::info("Registered enabled sinks on first player graph.");
					sinksRegistered = settings.backstab || settings.parry;
					acceptEvents = sinksRegistered;
				} else logger::error("First player animation graph unavailable; sinks not registered.");
			}
			return RE::BSEventNotifyControl::kContinue;
		}
	};
}

SKSEPluginLoad(const SKSE::LoadInterface* skse)
{
	SKSE::Init(skse, { .trampoline = true, .trampolineSize = 256 });
	settings.Load();
	if (!ES::InstallMainUpdate(Frame)) return false;
	SKSE::GetMessagingInterface()->RegisterListener([](SKSE::MessagingInterface::Message* message) {
		switch (message->type) {
		case SKSE::MessagingInterface::kDataLoaded: {
			static LoadGame load;
			RE::ScriptEventSourceHolder::GetSingleton()->AddEventSink<RE::TESLoadGameEvent>(&load);
			static MainMenu menu;
			RE::UI::GetSingleton()->AddEventSink(&menu);
			break;
		}
		case SKSE::MessagingInterface::kSaveGame: {
			if (const auto suspended = ghost.Suspend()) {
				ApplyGhost(suspended);
				resumeGhost = eventEpoch.load();
			}
			break;
		}
		case SKSE::MessagingInterface::kPreLoadGame:
			ResetSession(true);
			break;
		case SKSE::MessagingInterface::kPostLoadGame:
			acceptEvents = sinksRegistered;
			break;
		case SKSE::MessagingInterface::kNewGame:
			ResetSession(false);
			sinksRegistered = false;
			break;
		}
	});
	return true;
}
