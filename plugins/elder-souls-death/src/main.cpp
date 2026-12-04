#include "BedActivation.h"
#include "EntryWarnings.h"
#include "QuestRunning.h"
#include <SimpleIni.h>
#include <array>
#include <atomic>
#include <chrono>
#include <cstring>
#include <optional>
#include <random>
#include <utility>

namespace
{
	using Clock = std::chrono::steady_clock;
	using ScriptObject = RE::BSTSmartPointer<RE::BSScript::Object>;
	constexpr auto kScript = "ESDeathNative";
	constexpr std::uint32_t kRecord = 0x45534454;
	constexpr std::uint32_t kActive = 1, kCollapsed = 2, kPrepared = 4, kSwimCorrection = 8, kKillMoveRestored = 16;

	struct GoldSettings
	{
		bool onKill{ true };
		bool skillTraining{ true };
		bool grave{ true };
	} gold;
	bool restrictSaving{ true };

	void LoadSettings()
	{
		CSimpleIniA ini;
		ini.SetUnicode();
		const auto result = ini.LoadFile("Data/SKSE/Plugins/ElderSoulsDeath.ini");
		if (result < 0) logger::warn("ElderSoulsDeath.ini could not be loaded ({}); keeping Classic defaults", result);
		gold.onKill = ini.GetBoolValue("Gold", "bGoldOnKill", true);
		gold.skillTraining = ini.GetBoolValue("Gold", "bSkillTraining", true);
		gold.grave = ini.GetBoolValue("Gold", "bGraveHoldsGold", true);
		restrictSaving = ini.GetBoolValue("Saving", "bRestrictSaving", true);
		logger::info("Gold settings: bGoldOnKill={}, bSkillTraining={}, bGraveHoldsGold={}",
			gold.onKill, gold.skillTraining, gold.grave);
		logger::info("Saving settings: bRestrictSaving={}", restrictSaving);
	}

	bool IsGoldOnKillEnabled(RE::StaticFunctionTag*) { return gold.onKill; }
	bool IsSkillTrainingEnabled(RE::StaticFunctionTag*) { return gold.skillTraining; }
	bool IsGraveGoldEnabled(RE::StaticFunctionTag*) { return gold.grave; }
	bool IsSaveRestricted(RE::StaticFunctionTag*) { return restrictSaving; }

	// Every engine save path refuses while byCharGenFlag bit 0 is set. Every other script in the load order that blocks
	// saving also sets bit 1, which blocks waiting and sleeping, so bit 1 tells another script's block apart from ours.
	using CharGenFlag = RE::PlayerCharacter::ByCharGenFlag;

	bool CharGenFlagSet(CharGenFlag flag)
	{
		auto player = RE::PlayerCharacter::GetSingleton();
		return player && player->GetGameStatsData().byCharGenFlag.any(flag);
	}

	bool IsSavingBlocked(RE::StaticFunctionTag*) { return CharGenFlagSet(CharGenFlag::kDisableSaving); }
	bool IsWaitingBlocked(RE::StaticFunctionTag*) { return CharGenFlagSet(CharGenFlag::kDisableWaiting); }

	// Writes only bit 0, unlike Game.SetInChargen, so another script's waiting block survives.
	void SetSavingBlocked(RE::StaticFunctionTag*, bool blocked)
	{
		auto player = RE::PlayerCharacter::GetSingleton();
		if (!player || CharGenFlagSet(CharGenFlag::kDisableSaving) == blocked) return;
		player->GetGameStatsData().byCharGenFlag.set(blocked, CharGenFlag::kDisableSaving);
		logger::info("Saving {}", blocked ? "blocked" : "opened");
	}

	// SKSE runs the save callback only while the engine writes a save, so a refused save never counts.
	std::atomic_int32_t savesWritten{};
	std::int32_t SaveCount(RE::StaticFunctionTag*) { return savesWritten.load(); }

	// Changes on every load and new game. The random start keeps a stack resumed from a save made in another session
	// from mistaking this session's value for its own.
	std::atomic_int32_t loadGeneration{ static_cast<std::int32_t>(std::random_device{}() & 0x7FFFFFFF) };
	std::int32_t LoadGeneration(RE::StaticFunctionTag*) { return loadGeneration.load(); }

	struct SavedState
	{
		std::uint32_t flags{};
		float paralysisAdded{};
		float previousKillMove{ 1.0F };
		RE::FormID normalRace{};
		RE::FormID changeQuest{};
	};
	SavedState state;
	std::atomic_bool protectedPlayer{};
	std::uint64_t generation{};
	bool revertPending{};
	bool revertReturned{};
	bool shutdownPending{};
	RE::TESGlobal* killMove{};
	bool killMoveSuppressed{};
	std::uint32_t lastRagdollLog{ ~0U }, lastArrivalLog{ ~0U };
	std::atomic_uint64_t lastBlockedIdle{};
	std::array<RE::NiPoint3, 5> previousBones{};
	Clock::time_point sampledAt{}, stableSince{}, firstSampledAt{};

	bool Synced(RE::PlayerCharacter* player)
	{
		bool synced = false;
		player->GetGraphVariableBool("bIsSynced", synced);
		return player->IsInKillMove() || synced;
	}

	bool BeastRace(RE::TESRace* race)
	{
		if (!race) return true;
		const std::string_view id = race->GetFormEditorID();
		return race->GetFormID() == 0xCDD84 || id.find("Werewolf") != id.npos ||
			id.find("Werebear") != id.npos || id.find("VampireBeast") != id.npos;
	}

	ScriptObject BoundScript(RE::TESForm* form, const char* type)
	{
		ScriptObject object;
		auto vm = RE::BSScript::Internal::VirtualMachine::GetSingleton();
		if (form && vm) {
			auto handle = vm->GetObjectHandlePolicy()->GetHandleForObject(form->GetFormType(), form);
			vm->FindBoundObject(handle, type, object);
		}
		return object;
	}

	template <class T>
	T* Property(const ScriptObject& object, const char* name)
	{
		auto value = object ? object->GetProperty(name) : nullptr;
		return value && value->IsObject() ? value->Unpack<T*>() : nullptr;
	}

	class Returned final : public RE::BSScript::IStackCallbackFunctor
	{
	public:
		Returned(std::uint64_t token, bool shutdown) : token(token), shutdown(shutdown) {}
		void operator()(RE::BSScript::Variable) override
		{
			SKSE::GetTaskInterface()->AddTask([token = token, shutdown = shutdown] {
				if (token != generation) return;
				if (shutdown) shutdownPending = false;
				else {
					revertPending = false;
					revertReturned = true;
				}
			});
		}
		void SetObject(const ScriptObject&) override {}
	private:
		std::uint64_t token;
		bool shutdown;
	};

	bool Dispatch(ScriptObject object, const char* method, bool shutdown = false)
	{
		auto vm = RE::BSScript::Internal::VirtualMachine::GetSingleton();
		if (!vm || !object) return false;
		RE::BSTSmartPointer<RE::BSScript::IStackCallbackFunctor> result{ new Returned(generation, shutdown) };
		return vm->DispatchMethodCall(object, method, RE::MakeFunctionArguments(), result);
	}

	bool IsReferenceAvailable(RE::StaticFunctionTag*, RE::TESObjectREFR* reference)
	{
		if (!reference || reference->IsDisabled() || reference->IsDeleted()) return false;
		if (auto enableParent = reference->extraList.GetByType<RE::ExtraEnableStateParent>()) {
			auto parent = enableParent->parent.get();
			const bool opposite = (enableParent->flags & 0x01) != 0;
			if (!parent || parent->IsDeleted() || parent->IsDisabled() != opposite) return false;
		}
		return true;
	}

	bool CanUseOwnedBed(RE::StaticFunctionTag*, RE::TESObjectREFR* bed)
	{
		auto player = RE::PlayerCharacter::GetSingleton();
		if (!player || !IsReferenceAvailable(nullptr, bed) || !bed->GetBaseObject() ||
			!bed->GetBaseObject()->Is(RE::FormType::Furniture)) return false;
		auto ownership = bed->extraList.GetByType<RE::ExtraOwnership>();
		auto owner = ownership ? ownership->owner : nullptr;
		if (!owner && bed->GetParentCell()) owner = bed->GetParentCell()->GetOwner();
		bool allowed = owner && owner == player->GetActorBase();
		std::int32_t required = -1, rank = -1;
		if (auto faction = owner ? owner->As<RE::TESFaction>() : nullptr) {
			auto extraRank = bed->extraList.GetByType<RE::ExtraRank>();
			required = extraRank ? extraRank->rank : -1;
			rank = player->GetFactionRank(faction, true);
			allowed = player->IsInFaction(faction) && rank >= required;
		}
		logger::info("Bed {:08X}: owner={:08X}, rank={}, required={}, accepted={}",
			bed->GetFormID(), owner ? owner->GetFormID() : 0, rank, required, allowed);
		return allowed;
	}

	struct ActivatedBed
	{
		RE::ObjectRefHandle reference;
		BedActivation when;
	};
	std::optional<ActivatedBed> activatedBed;

	// ActivateRef (AE 19796) sends this before the base object's Activate, for crosshair, Papyrus and console activation
	// alike. Every player activation replaces the record, so only the bed whose Sleep menu is open can be credited.
	class BedActivationSink final : public RE::BSTEventSink<RE::TESActivateEvent>
	{
		RE::BSEventNotifyControl ProcessEvent(const RE::TESActivateEvent* event, RE::BSTEventSource<RE::TESActivateEvent>*) override
		{
			auto player = RE::PlayerCharacter::GetSingleton();
			if (!event || !player || event->actionRef.get() != player) return RE::BSEventNotifyControl::kContinue;
			activatedBed.reset();
			auto bed = event->objectActivated.get();
			auto base = bed ? bed->GetBaseObject() : nullptr;
			auto root = bed ? bed->Get3D() : nullptr;
			auto markers = root ? RE::BSFurnitureMarkerNode::FindBSFurnitureMarkerNode(root) : nullptr;
			std::optional<std::uint16_t> firstMarker;
			if (markers && !markers->markers.empty()) firstMarker = markers->markers[0].animationType.underlying();
			auto cell = player->GetParentCell();
			if (!cell || !OpensSleepMenu(base && base->Is(RE::FormType::Furniture), firstMarker)) return RE::BSEventNotifyControl::kContinue;
			activatedBed = ActivatedBed{ bed->CreateRefHandle(), { cell->GetFormID(), RE::Calendar::GetSingleton()->GetCurrentGameTime() } };
			logger::info("Bed activated: {:08X} in cell {:08X} at game day {}", bed->GetFormID(), cell->GetFormID(), activatedBed->when.gameDays);
			return RE::BSEventNotifyControl::kContinue;
		}
	} bedActivationSink;

	// Returns the bed whose activation opened the Sleep menu for the sleep that started at sleepStartTime, and forgets it.
	RE::TESObjectREFR* LastActivatedBed(RE::StaticFunctionTag*, float sleepStartTime)
	{
		const auto record = std::exchange(activatedBed, std::nullopt);
		if (!record) return nullptr;
		auto player = RE::PlayerCharacter::GetSingleton();
		auto cell = player ? player->GetParentCell() : nullptr;
		auto bed = record->reference.get();
		const bool credited = bed && cell && CreditsSleep(record->when, cell->GetFormID(), sleepStartTime);
		logger::info("Sleep at game day {}: activated bed {:08X} from cell {:08X} at game day {}, player cell {:08X}, credited={}",
			sleepStartTime, bed ? bed->GetFormID() : 0, record->when.cell, record->when.gameDays, cell ? cell->GetFormID() : 0, credited);
		return credited ? bed.get() : nullptr;
	}

	void RestoreKillMove(const char* reason)
	{
		if (killMove) killMove->value = state.previousKillMove;
		killMoveSuppressed = false;
		if (state.flags & kActive) state.flags |= kKillMoveRestored;
		logger::info("Restored KillMove={} ({})", state.previousKillMove, reason);
	}

	void SuppressKillMove()
	{
		if (!killMove || killMoveSuppressed || (state.flags & kKillMoveRestored)) return;
		killMove->value = 0;
		killMoveSuppressed = true;
	}

	bool BeginDeathProtection(RE::StaticFunctionTag*)
	{
		auto player = RE::PlayerCharacter::GetSingleton();
		if (!player) return false;
		if (!(state.flags & kActive)) {
			state = {};
			state.flags = kActive;
			if (killMove) state.previousKillMove = killMove->value;
			protectedPlayer.store(true);
			++generation;
			logger::info("Death protection engaged: paired-idle and decapitation guards active, killmove selection {}",
				killMove ? "disabled" : "unchanged because the KillMove global is missing");
		}
		SuppressKillMove();
		if (state.flags & (kCollapsed | kPrepared)) return true;
		if (!player->Is3DLoaded() || Synced(player)) return false;
		auto process = player->GetActorRuntimeData().currentProcess;
		if (!process || !process->middleHigh) return false;
		auto values = player->AsActorValueOwner();
		state.paralysisAdded = std::max(0.0F, 1.0F - values->GetActorValue(RE::ActorValue::kParalysis));
		values->ModActorValue(RE::ACTOR_VALUE_MODIFIER::kTemporary, RE::ActorValue::kParalysis, state.paralysisAdded);
		process->KnockParalyze(player);
		state.flags |= kCollapsed;
		sampledAt = {};
		logger::info("Collapse requested: temporary paralysis contribution={}", state.paralysisAdded);
		return true;
	}

	bool IsPlayerRagdollSettled(RE::StaticFunctionTag*)
	{
		auto player = RE::PlayerCharacter::GetSingleton();
		if (!player || !player->Is3DLoaded() || Synced(player)) return false;
		auto knock = player->AsActorState()->GetKnockState();
		const bool ragdoll = player->IsInRagdollState();
		if (knock == RE::KNOCK_STATE_ENUM::kGetUp || knock == RE::KNOCK_STATE_ENUM::kQueued ||
			knock == RE::KNOCK_STATE_ENUM::kExplodeLeadIn || knock == RE::KNOCK_STATE_ENUM::kOutLeadIn) return false;
		if (!ragdoll && knock == RE::KNOCK_STATE_ENUM::kNormal) {
			return !(state.flags & kCollapsed) || (state.flags & kPrepared) ||
				(state.normalRace && player->GetRace()->GetFormID() == state.normalRace);
		}
		constexpr std::array names{ "NPC Pelvis [Pelv]", "NPC Head [Head]", "NPC L Hand [LHnd]", "NPC R Hand [RHnd]", "NPC L Foot [Lft ]" };
		std::array<RE::NiPoint3, names.size()> bones;
		for (std::size_t i = 0; i < names.size(); ++i) {
			auto node = player->GetNodeByName(names[i]);
			bones[i] = node ? node->world.translate : player->Get3D()->world.translate;
		}
		const auto now = Clock::now();
		float motion = 0;
		if (sampledAt != Clock::time_point{}) {
			const float seconds = std::chrono::duration<float>(now - sampledAt).count();
			if (seconds <= 0) return false;
			for (std::size_t i = 0; i < bones.size(); ++i) motion = std::max(motion, bones[i].GetDistance(previousBones[i]) / seconds);
		}
		if (sampledAt == Clock::time_point{}) firstSampledAt = now;
		if (sampledAt == Clock::time_point{} || motion > 3.0F) stableSince = now;
		previousBones = bones;
		sampledAt = now;
		const float stable = std::chrono::duration<float>(now - stableSince).count();
		// A body floating in water keeps drifting, so it counts as settled after a short allowance.
		const bool floating = player->IsInWater() || player->AsActorState()->IsSwimming();
		const bool settled = stable >= 0.5F || (floating && now - firstSampledAt >= std::chrono::seconds(2));
		const auto logState = static_cast<std::uint32_t>(knock) << 2 | std::uint32_t(ragdoll) << 1 | std::uint32_t(settled);
		if (logState != lastRagdollLog) {
			lastRagdollLog = logState;
			logger::info("Ragdoll: knock={}, ragdoll={}, bone speed={}, stable seconds={}, settled={}",
				static_cast<std::uint32_t>(knock), ragdoll, motion, stable, settled);
		}
		return settled;
	}

	void ReleaseCollapse(RE::PlayerCharacter* player)
	{
		if (state.paralysisAdded != 0) {
			player->AsActorValueOwner()->ModActorValue(RE::ACTOR_VALUE_MODIFIER::kTemporary,
				RE::ActorValue::kParalysis, -state.paralysisAdded);
			state.paralysisAdded = 0;
		}
	}

	bool PreparePlayerForMove(RE::StaticFunctionTag*, bool force)
	{
		auto player = RE::PlayerCharacter::GetSingleton();
		if (!player || (!force && (!(state.flags & kActive) || !IsPlayerRagdollSettled(nullptr)))) return false;
		RE::BSTSmartPointer<RE::BSAnimationGraphManager> manager;
		if (player->GetAnimationGraphManager(manager) && manager) {
			RE::BSSpinLockGuard lock(manager->GetRuntimeData().updateLock);
			for (const auto& graph : manager->graphs) {
				if (graph && graph->HasRagdoll() && !graph->RemoveRagdollFromWorld()) {
					if (!force) return false;
					logger::warn("Forced move: a ragdoll could not be removed from its graph world");
				}
			}
		} else if (!force) return false;
		ReleaseCollapse(player);
		state.flags |= kPrepared;
		logger::info("Move prepared{}: ragdolls removed from graph worlds, native paralysis released", force ? " after the respawn deadline" : "");
		return true;
	}

	bool FinishPlayerArrival(RE::StaticFunctionTag*)
	{
		auto player = RE::PlayerCharacter::GetSingleton();
		if (!player || !(state.flags & kPrepared) || !player->Is3DLoaded() || Synced(player)) return false;
		auto holder = static_cast<RE::IAnimationGraphManagerHolder*>(player);
		std::int32_t getUpType = 0;
		holder->GetGraphVariableInt("iGetUpType", getUpType);
		if (getUpType == 2 && !player->IsInWater() && !(state.flags & kSwimCorrection)) {
			auto process = player->GetActorRuntimeData().currentProcess;
			if (!process || !process->middleHigh) return false;
			holder->SetGraphVariableInt("iGetUpType", 0);
			process->KnockExplosion(player, player->GetPosition(), 0.0F);
			state.flags |= kSwimCorrection;
			logger::info("Arrival: corrected swimming get-up on land with zero-force knockdown");
			return false;
		}
		const bool ready = !player->IsInWater() && !player->AsActorState()->IsSwimming() &&
			player->AsActorState()->GetKnockState() == RE::KNOCK_STATE_ENUM::kNormal && !player->IsInRagdollState();
		if (ready && !(state.flags & kKillMoveRestored)) RestoreKillMove("arrival complete");
		const auto logState = static_cast<std::uint32_t>(getUpType) << 2 | std::uint32_t(player->AsActorState()->IsSwimming()) << 1 | std::uint32_t(ready);
		if (logState != lastArrivalLog) {
			lastArrivalLog = logState;
			logger::info("Arrival: getUpType={}, swimming={}, ready={}", getUpType, player->AsActorState()->IsSwimming(), ready);
		}
		return ready;
	}

	const char* ChangeScript(RE::TESQuest* quest)
	{
		return quest && quest->GetFormID() == 0x2BA16 ? "PlayerWerewolfChangeScript" : "DLC1PlayerVampireChangeScript";
	}

	struct TransformationQuests
	{
		RE::TESQuest* wolf;
		RE::TESQuest* vampire;
	};

	TransformationQuests FindTransformationQuests()
	{
		auto data = RE::TESDataHandler::GetSingleton();
		return { RE::TESForm::LookupByID<RE::TESQuest>(0x2BA16), data ? data->LookupForm<RE::TESQuest>(0x71D0, "Dawnguard.esm") : nullptr };
	}

	bool Running(const RE::TESQuest* quest)
	{
		return quest && PapyrusQuestRunning(quest->data.flags.underlying(), quest->promoteTask != nullptr);
	}

	bool IsPlayerTransformationActive(RE::StaticFunctionTag*)
	{
		const auto quests = FindTransformationQuests();
		return Running(quests.wolf) || Running(quests.vampire);
	}

	bool IsPlayerTransformationReverted(RE::StaticFunctionTag*)
	{
		auto player = RE::PlayerCharacter::GetSingleton();
		if (!player || !player->Is3DLoaded() || BeastRace(player->GetRace())) return false;
		if (!state.normalRace) return true;
		if (player->GetRace()->GetFormID() != state.normalRace || revertPending || shutdownPending) return false;
		auto quest = RE::TESForm::LookupByID<RE::TESQuest>(state.changeQuest);
		if (!quest) return false;
		if (Running(quest)) {
			if (!revertReturned) return false;
			shutdownPending = Dispatch(BoundScript(quest, ChangeScript(quest)), "Shutdown", true);
			return false;
		}
		logger::info("Transformation cleanup complete: race={:08X}, expected={:08X}, quest stopped", player->GetRace()->GetFormID(), state.normalRace);
		return true;
	}

	bool RevertPlayerTransformation(RE::StaticFunctionTag*)
	{
		auto player = RE::PlayerCharacter::GetSingleton();
		if (!player || !(state.flags & kActive) || Synced(player)) return false;
		if (revertPending || state.normalRace) return true;
		auto race = player->GetRace();
		if (!BeastRace(race)) return true;
		const auto quests = FindTransformationQuests();
		const bool vampire = race && std::string_view(race->GetFormEditorID()).find("VampireBeast") != std::string_view::npos;
		auto quest = vampire ? quests.vampire : quests.wolf;
		auto object = BoundScript(quest, ChangeScript(quest));
		auto tracking = Property<RE::TESQuest>(object, vampire ? "VampireTrackingQuest" : "CompanionsTrackingQuest");
		auto trackingObject = BoundScript(tracking, vampire ? "DLC1VampireTrackingQuest" : "CompanionsHousekeepingScript");
		auto normal = Property<RE::TESRace>(trackingObject, vampire ? "PlayerRace" : "PlayerOriginalRace");
		if (!Running(quest) || !normal || BeastRace(normal)) {
			logger::error("Cannot revert race {:08X}: owning transformation quest or recorded normal race is unavailable", race ? race->GetFormID() : 0);
			return false;
		}
		state.normalRace = normal->GetFormID();
		state.changeQuest = quest->GetFormID();
		revertReturned = false;
		revertPending = Dispatch(object, "ActuallyShiftBackIfNecessary");
		if (!revertPending) {
			state.normalRace = state.changeQuest = 0;
			logger::error("Transformation request could not enter the Papyrus VM");
			return false;
		}
		logger::info("Transformation requested: race before={:08X}, recorded normal race={:08X}, quest={:08X}", race->GetFormID(), state.normalRace, state.changeQuest);
		return true;
	}

	void EndDeathProtection(RE::StaticFunctionTag*)
	{
		if (!(state.flags & kActive)) return;
		if (auto player = RE::PlayerCharacter::GetSingleton()) ReleaseCollapse(player);
		if (!(state.flags & kKillMoveRestored)) RestoreKillMove("end or abort");
		const float previousKillMove = state.previousKillMove;
		state = {};
		state.previousKillMove = previousKillMove;
		protectedPlayer.store(false);
		++generation;
		revertPending = revertReturned = shutdownPending = false;
		sampledAt = {};
		logger::info("Death protection ended; restored only native-owned state");
	}

	using Decapitate = bool(RE::Actor*);
	Decapitate* originalDecapitate{};
	bool GuardDecapitation(RE::Actor* actor)
	{
		if (protectedPlayer.load() && actor == RE::PlayerCharacter::GetSingleton()) {
			logger::info("Blocked player decapitation during accepted death");
			return false;
		}
		return originalDecapitate(actor);
	}

	using SpecialIdle = bool(RE::AIProcess*, RE::Actor*, RE::DEFAULT_OBJECT, RE::TESIdleForm*, bool, bool, RE::TESObjectREFR*);
	SpecialIdle* originalIdle{};
	bool GuardIdle(RE::AIProcess* process, RE::Actor* actor, RE::DEFAULT_OBJECT action, RE::TESIdleForm* idle, bool check, bool force, RE::TESObjectREFR* target)
	{
		auto player = RE::PlayerCharacter::GetSingleton();
		if (protectedPlayer.load() && (target == player || (actor == player && target && target != player))) {
			const auto key = std::uint64_t(actor ? actor->GetFormID() : 0) << 32 | (idle ? idle->GetFormID() : 0);
			if (lastBlockedIdle.exchange(key) != key) {
				logger::info("Blocked paired idle involving protected player: actor={:08X}, idle={:08X}", actor ? actor->GetFormID() : 0, idle ? idle->GetFormID() : 0);
			}
			return false;
		}
		return originalIdle(process, actor, action, idle, check, force, target);
	}

	std::uintptr_t EntryHook(std::uintptr_t address, std::span<const std::uint8_t> prefix, std::uintptr_t hook)
	{
		auto& trampoline = SKSE::GetTrampoline();
		auto code = static_cast<std::uint8_t*>(trampoline.allocate(prefix.size() + 14));
		std::memcpy(code, prefix.data(), prefix.size());
		constexpr std::array<std::uint8_t, 6> jump{ 0xFF, 0x25, 0, 0, 0, 0 };
		std::memcpy(code + prefix.size(), jump.data(), jump.size());
		const auto continuation = address + prefix.size();
		std::memcpy(code + prefix.size() + jump.size(), &continuation, sizeof(continuation));
		trampoline.write_branch<5>(address, hook);
		if (prefix.size() > 5) REL::safe_fill(address + 5, 0x90, prefix.size() - 5);
		return reinterpret_cast<std::uintptr_t>(code);
	}

	bool entryWarningsAvailable{};
	bool gameStarted{};
	std::array<bool, 3> hookNoticeShown{};

	void ShowHookNotices()
	{
		auto ui = RE::UI::GetSingleton();
		if (!gameStarted || !ui || !ui->IsMenuOpen(RE::HUDMenu::MENU_NAME)) return;
		const std::array available{ entryWarningsAvailable, originalIdle != nullptr, originalDecapitate != nullptr };
		constexpr std::array messages{
			"Elder Souls - Death: entry warnings unavailable on this game version.",
			"Elder Souls - Death: killmove protection unavailable on this game version.",
			"Elder Souls - Death: decapitation protection unavailable on this game version."
		};
		std::string message;
		for (std::size_t i = 0; i < available.size(); ++i) {
			if (!available[i] && !hookNoticeShown[i]) {
				hookNoticeShown[i] = true;
				if (!message.empty()) message += "\n";
				message += messages[i];
			}
		}
		if (!message.empty()) RE::DebugMessageBox(message.c_str());
	}

	class HookNoticeSink final : public RE::BSTEventSink<RE::MenuOpenCloseEvent>
	{
		RE::BSEventNotifyControl ProcessEvent(const RE::MenuOpenCloseEvent* event, RE::BSTEventSource<RE::MenuOpenCloseEvent>*) override
		{
			if (event && event->opening && event->menuName == RE::HUDMenu::MENU_NAME) {
				SKSE::GetTaskInterface()->AddTask(ShowHookNotices);
			}
			return RE::BSEventNotifyControl::kContinue;
		}
	} hookNoticeSink;

	std::string HexBytes(std::span<const std::uint8_t> bytes)
	{
		constexpr char digits[]{ "0123456789ABCDEF" };
		std::string text;
		text.reserve(bytes.size() * 3);
		for (auto byte : bytes) {
			text.push_back(digits[byte >> 4]);
			text.push_back(digits[byte & 15]);
			text.push_back(' ');
		}
		return text;
	}

	// Looks IDs up without CommonLib's fatal path, so a missing ID disables only its feature.
	template <std::size_t N>
	std::array<std::uintptr_t, N> AddressesOf(const std::array<std::uint64_t, N>& ids)
	{
		std::array<std::uintptr_t, N> found{};
		const auto base = REL::Module::get().base();
		for (const auto& mapping : REL::Offset2ID{}) {
			for (std::size_t i = 0; i < N; ++i) {
				if (mapping.id == ids[i]) found[i] = base + mapping.offset;
			}
		}
		for (std::size_t i = 0; i < N; ++i) {
			if (!found[i]) logger::error("Address Library has no ID {}; the feature that needs it is disabled", ids[i]);
		}
		return found;
	}

	template <class T>
	T* VerifiedHook(std::uintptr_t address, std::span<const std::uint8_t> prefix, T* hook, const char* feature)
	{
		if (!address) return nullptr;
		auto found = std::span{ reinterpret_cast<const std::uint8_t*>(address), prefix.size() };
		if (std::memcmp(found.data(), prefix.data(), prefix.size())) {
			logger::error("{} hook disabled: expected [{}], found [{}]", feature, HexBytes(prefix), HexBytes(found));
			return nullptr;
		}
		try {
			return reinterpret_cast<T*>(EntryHook(address, prefix, reinterpret_cast<std::uintptr_t>(hook)));
		} catch (const std::exception& error) {
			logger::error("{} hook installation failed: {}; expected [{}], found [{}]", feature, error.what(), HexBytes(prefix), HexBytes(found));
			return nullptr;
		}
	}

	void InstallHooks()
	{
		const auto addresses = AddressesOf(std::array{ RELOCATION_ID(36631, 37639).id(), RELOCATION_ID(38290, 39256).id(),
			REL::ID(40548).id(), REL::ID(19796).id() });  // es-audit: ae-only 40548+0x10D calls 19796
		constexpr std::array<std::uint8_t, 6> decapitatePrefix{ 0x40, 0x53, 0x48, 0x83, 0xEC, 0x40 };
		constexpr std::array<std::uint8_t, 5> idlePrefix{ 0x44, 0x89, 0x44, 0x24, 0x18 };
		originalDecapitate = VerifiedHook(addresses[0], decapitatePrefix, GuardDecapitation, "Decapitation protection");
		originalIdle = VerifiedHook(addresses[1], idlePrefix, GuardIdle, "Killmove protection");
		try {
			entryWarningsAvailable = EntryWarnings::Install(addresses[2], addresses[3]);
		} catch (const std::exception& error) {
			logger::error("Entry warning hook installation failed: {}", error.what());
		}
	}

	void Reset(SKSE::SerializationInterface*)
	{
		loadGeneration.store((loadGeneration.load() + 1) & 0x7FFFFFFF);
		if ((state.flags & kActive) && !(state.flags & kKillMoveRestored)) RestoreKillMove("discarding previous game");
		const float previousKillMove = state.previousKillMove;
		state = {};
		state.previousKillMove = previousKillMove;
		protectedPlayer.store(false);
		++generation;
		revertPending = revertReturned = shutdownPending = killMoveSuppressed = false;
		sampledAt = {};
		EntryWarnings::Reset();
		activatedBed.reset();
	}

	void Save(SKSE::SerializationInterface* serial)
	{
		++savesWritten;
		if (!serial->WriteRecord(kRecord, 1, state)) logger::error("Cannot save native death ownership state");
		EntryWarnings::Save(serial);
	}

	void Load(SKSE::SerializationInterface* serial)
	{
		std::uint32_t type, version, length;
		while (serial->GetNextRecordInfo(type, version, length)) {
			if (EntryWarnings::LoadRecord(serial, type, version, length)) continue;
			if (type != kRecord || version != 1 || length != sizeof(SavedState)) continue;
			SavedState saved;
			if (serial->ReadRecordData(saved) != sizeof(saved)) continue;
			state = saved;
			if (state.normalRace && !serial->ResolveFormID(state.normalRace, state.normalRace)) state.normalRace = 0xFFFFFFFF;
			if (state.changeQuest && !serial->ResolveFormID(state.changeQuest, state.changeQuest)) state.changeQuest = 0xFFFFFFFF;
			protectedPlayer.store((state.flags & kActive) != 0);
			// A revert dispatched before the save cannot call back after it; the race check decides instead.
			revertReturned = state.normalRace != 0;
			revertPending = shutdownPending = false;
			logger::info("Restored native death state: flags={}, normal race={:08X}", state.flags, state.normalRace);
		}
	}

	bool Register(RE::BSScript::IVirtualMachine* vm)
	{
		vm->RegisterFunction("BeginDeathProtection", kScript, BeginDeathProtection);
		vm->RegisterFunction("EndDeathProtection", kScript, EndDeathProtection);
		vm->RegisterFunction("IsPlayerRagdollSettled", kScript, IsPlayerRagdollSettled);
		vm->RegisterFunction("CanUseOwnedBed", kScript, CanUseOwnedBed);
		vm->RegisterFunction("LastActivatedBed", kScript, LastActivatedBed);
		vm->RegisterFunction("RevertPlayerTransformation", kScript, RevertPlayerTransformation);
		vm->RegisterFunction("IsPlayerTransformationReverted", kScript, IsPlayerTransformationReverted);
		vm->RegisterFunction("PreparePlayerForMove", kScript, PreparePlayerForMove);
		vm->RegisterFunction("IsPlayerTransformationActive", kScript, IsPlayerTransformationActive);
		vm->RegisterFunction("FinishPlayerArrival", kScript, FinishPlayerArrival);
		vm->RegisterFunction("IsGoldOnKillEnabled", kScript, IsGoldOnKillEnabled);
		vm->RegisterFunction("IsSkillTrainingEnabled", kScript, IsSkillTrainingEnabled);
		vm->RegisterFunction("IsGraveGoldEnabled", kScript, IsGraveGoldEnabled);
		vm->RegisterFunction("IsSaveRestricted", kScript, IsSaveRestricted);
		vm->RegisterFunction("IsSavingBlocked", kScript, IsSavingBlocked);
		vm->RegisterFunction("IsWaitingBlocked", kScript, IsWaitingBlocked);
		vm->RegisterFunction("SetSavingBlocked", kScript, SetSavingBlocked);
		vm->RegisterFunction("SaveCount", kScript, SaveCount);
		vm->RegisterFunction("LoadGeneration", kScript, LoadGeneration);
		vm->RegisterFunction("IsReferenceAvailable", kScript, IsReferenceAvailable);
		EntryWarnings::Register(vm);
		return true;
	}
}

SKSEPluginLoad(const SKSE::LoadInterface* skse)
{
	SKSE::Init(skse, { .logName = "ElderSoulsDeath", .trampoline = true, .trampolineSize = 128 });
	if (REL::Module::get().version() < SKSE::RUNTIME_SSE_1_6_1170) return false;
	InstallHooks();
	LoadSettings();
	auto serial = SKSE::GetSerializationInterface();
	serial->SetUniqueID(kRecord);
	serial->SetSaveCallback(Save);
	serial->SetLoadCallback(Load);
	serial->SetRevertCallback(Reset);
	SKSE::GetMessagingInterface()->RegisterListener([](SKSE::MessagingInterface::Message* message) {
		if (message->type == SKSE::MessagingInterface::kDataLoaded) {
			EntryWarnings::DataLoaded();
			RE::UI::GetSingleton()->AddEventSink<RE::MenuOpenCloseEvent>(&hookNoticeSink);
			RE::ScriptEventSourceHolder::GetSingleton()->AddEventSink<RE::TESActivateEvent>(&bedActivationSink);
			killMove = RE::TESForm::LookupByEditorID<RE::TESGlobal>("KillMove");
			logger::info("Native death bridge loaded: KillMove global={:08X}", killMove ? killMove->GetFormID() : 0);
		} else if (message->type == SKSE::MessagingInterface::kPostLoadGame && (state.flags & kActive) &&
			!(state.flags & kKillMoveRestored) && killMove) {
			killMove->value = state.previousKillMove;
			killMoveSuppressed = false;
			logger::info("Restored pre-protection KillMove={} from a save with an unfinished respawn; the resumed respawn suppresses it again",
				state.previousKillMove);
		}
		if (message->type == SKSE::MessagingInterface::kPreLoadGame || message->type == SKSE::MessagingInterface::kNewGame) {
			gameStarted = false;
			EntryWarnings::Reset();
		}
		if (message->type == SKSE::MessagingInterface::kPostLoadGame || message->type == SKSE::MessagingInterface::kNewGame) {
			gameStarted = true;
			EntryWarnings::WorldLoaded();
			SKSE::GetTaskInterface()->AddTask(ShowHookNotices);
		}
	});
	return SKSE::GetPapyrusInterface()->Register(Register);
}
