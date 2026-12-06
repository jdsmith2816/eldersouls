#include "RE/B/ButtonEvent.h"
#include "RE/J/JournalMenu.h"
#include "RE/M/MenuControls.h"
#include "RE/M/MenuEventHandlerEx.h"
#include "RE/T/TweenMenu.h"
#include "RE/U/UIMessageQueue.h"
#include "BedActivation.h"
#include "DeathPresentation.h"
#include "DeathTasks.h"
#include "EntryWarnings.h"
#include "QuestRunning.h"
#include "StageConfirms.h"
#include <SimpleIni.h>
#include <array>
#include <atomic>
#include <chrono>
#include <cstring>
#include <format>
#include <memory>
#ifdef ES_DEATH_DIAGNOSTICS
#include <mutex>
#endif
#include <optional>
#include <random>
#include <utility>

namespace
{
	using Clock = std::chrono::steady_clock;
	using ScriptObject = RE::BSTSmartPointer<RE::BSScript::Object>;
	constexpr auto kScript = "ESDeathNative";
	constexpr std::uint32_t kRecord = 0x45534454;
	constexpr std::uint32_t kRecordVersion = 3;
	constexpr std::uint32_t kActive = 1, kCollapsed = 2, kPrepared = 4, kSwimCorrection = 8, kKillMoveRestored = 16, kRevertedCollapse = 32;

	struct GoldSettings
	{
		bool onKill{ true };
		bool skillTraining{ true };
		bool grave{ true };
	} gold;
	bool restrictSaving{ true };
	std::optional<bool> savingBeforeProtection;

	bool blockPlayerKillmoves{ true }, questReloadDeaths{ true };
	std::atomic_bool deathArmed{}, deathUnacknowledged{}, protectedPlayer{};
#ifdef ES_DEATH_DIAGNOSTICS
	std::mutex savingSnapshotMutex;
#endif
	Clock::time_point acknowledgementDeadline{};
	Clock::time_point recoveryEpoch{};
	Clock::duration recoveryPaused{};
	Clock::time_point recoveryPauseBegan{};

	// Menu mode freezes Papyrus, so a deadline read after a console or journal close would otherwise
	// treat the paused interval as elapsed. The menu sink and the death menu's pause-advancing update
	// record the interval; the read flushes it if the close event still saw the game paused.
	void NoteRecoveryPause()
	{
		auto ui = RE::UI::GetSingleton();
		const bool paused = ui && ui->GameIsPaused();
		const auto now = Clock::now();
		if (recoveryEpoch == Clock::time_point{}) recoveryEpoch = now;
		if (paused) {
			if (recoveryPauseBegan == Clock::time_point{}) recoveryPauseBegan = now;
			return;
		}
		if (recoveryPauseBegan == Clock::time_point{}) return;
		const auto elapsed = now - recoveryPauseBegan;
		recoveryPaused += elapsed;
		recoveryPauseBegan = {};
		logger::info("Recovery clock excluded {:.3f} seconds of menu pause", std::chrono::duration<float>(elapsed).count());
	}

	float RecoverySeconds(RE::StaticFunctionTag*)
	{
		NoteRecoveryPause();
		const auto now = Clock::now();
		auto paused = recoveryPaused;
		if (recoveryPauseBegan != Clock::time_point{}) paused += now - recoveryPauseBegan;
		return std::chrono::duration<float>(now - recoveryEpoch - paused).count();
	}

	// Papyrus natives run on the VM's main-thread turn. Reading both flags here, with no task deferral
	// and no second call, is one sample of that tick. A later call can observe a completed reveal.
	bool CharGenFlagSet(RE::PlayerCharacter::ByCharGenFlag flag);

	std::string SaveGateSample(RE::StaticFunctionTag*)
	{
		const bool active = protectedPlayer.load();
		const bool blocked = CharGenFlagSet(RE::PlayerCharacter::ByCharGenFlag::kDisableSaving);
		return std::format("{{\"savingActive\":{},\"savingBlocked\":{}}}", active, blocked);
	}
	using PlayerKill = void(RE::PlayerCharacter*, RE::Actor*, float, bool, bool);
	PlayerKill* originalPlayerKill{};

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
		blockPlayerKillmoves = ini.GetBoolValue("Death", "bBlockPlayerKillmoves", true);
		questReloadDeaths = ini.GetBoolValue("Death", "bQuestReloadDeaths", true);
		logger::info("Death settings: bBlockPlayerKillmoves={}, bQuestReloadDeaths={}", blockPlayerKillmoves, questReloadDeaths);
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
		blocked = blocked || protectedPlayer.load();
		auto player = RE::PlayerCharacter::GetSingleton();
		if (!player || CharGenFlagSet(CharGenFlag::kDisableSaving) == blocked) return;
		player->GetGameStatsData().byCharGenFlag.set(blocked, CharGenFlag::kDisableSaving);
		logger::info("Saving {}", blocked ? "blocked" : "opened");
	}

	void ReleaseSavingBlock()
	{
		const auto previous = std::exchange(savingBeforeProtection, std::nullopt);
		if (previous && !*previous && !IsWaitingBlocked(nullptr)) SetSavingBlocked(nullptr, false);
	}

	// SKSE runs the save callback only while the engine writes a save, so a refused save never counts.
	std::atomic_int32_t savesWritten{};
	std::int32_t SaveCount(RE::StaticFunctionTag*) { return savesWritten.load(); }

	// Changes on every load and new game. The random start keeps a stack resumed from a save made in another session
	// from mistaking this session's value for its own.
	std::atomic_int32_t loadGeneration{ static_cast<std::int32_t>(std::random_device{}() & 0x7FFFFFFF) };
	std::int32_t LoadGeneration(RE::StaticFunctionTag*) { return loadGeneration.load(); }
	bool discardedDeathRecord{};
	bool WasDeathStateDiscarded(RE::StaticFunctionTag*) { return discardedDeathRecord; }

	struct SavedState
	{
		std::uint32_t flags{};
		float paralysisAdded{};
		float previousKillMove{ 1.0F };
		RE::FormID normalRace{};
		RE::FormID changeQuest{};
		RE::FormID attacker{};
		float damage{};
	};
	SavedState state;
	std::uint64_t generation{};
	bool revertPending{};
	bool revertReturned{};
	bool shutdownPending{};
	RE::TESGlobal* killMove{};
	float initialKillMove{ 1.0F };
	bool killMoveSuppressed{};
	std::uint32_t lastRagdollLog{ ~0U }, lastArrivalLog{ ~0U };
	std::atomic_uint64_t lastBlockedIdle{};
	std::array<RE::NiPoint3, 5> previousBones{};
	Clock::time_point sampledAt{}, stableSince{}, firstSampledAt{};
	std::atomic_bool getUpEnded{};

	class GetUpSink final : public RE::BSTEventSink<RE::BSAnimationGraphEvent>
	{
		RE::BSEventNotifyControl ProcessEvent(const RE::BSAnimationGraphEvent* event, RE::BSTEventSource<RE::BSAnimationGraphEvent>*) override
		{
			if (event && event->holder == RE::PlayerCharacter::GetSingleton() && protectedPlayer.load() &&
				event->tag == "GetUpEnd" && !getUpEnded.exchange(true)) {
				logger::info("Recovery GetUpEnd received");
			}
			return RE::BSEventNotifyControl::kContinue;
		}
	} getUpSink;
#ifdef ES_DEATH_DIAGNOSTICS
	std::atomic_int32_t nextProbeRequest{};
	std::mutex probeResultMutex;
	std::int32_t probeResultRequest{};
	std::string probeResult;

	std::string ReadPresentationProbe(RE::StaticFunctionTag*, std::int32_t request)
	{
		std::lock_guard lock(probeResultMutex);
		return request == probeResultRequest ? probeResult : "";
	}
#endif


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
			DeathTasks::queue.Push([token = token, shutdown = shutdown] {
				if (token != generation) return;
				if (shutdown) {
					shutdownPending = false;
#ifdef ES_DEATH_DIAGNOSTICS
					logger::info("Transformation shutdown callback completed");
#endif
				} else {
					revertPending = false;
					revertReturned = true;
#ifdef ES_DEATH_DIAGNOSTICS
					logger::info("Transformation revert callback completed");
#endif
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
		std::unique_ptr<RE::BSScript::IFunctionArguments> arguments{ RE::MakeFunctionArguments() };
		return vm->DispatchMethodCall(object, method, arguments.get(), result);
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

	void CollapsePlayer(RE::PlayerCharacter* player, RE::AIProcess* process)
	{
		getUpEnded.store(false);
		player->AddAnimationGraphEventSink(&getUpSink);
		auto values = player->AsActorValueOwner();
		state.paralysisAdded = std::max(0.0F, 1.0F - values->GetActorValue(RE::ActorValue::kParalysis));
		values->ModActorValue(RE::ACTOR_VALUE_MODIFIER::kTemporary, RE::ActorValue::kParalysis, state.paralysisAdded);
		process->KnockParalyze(player);
		state.flags |= kCollapsed;
		sampledAt = {};
		logger::info("Collapse requested: temporary paralysis contribution={}", state.paralysisAdded);
	}

	bool BeginDeathProtection(RE::StaticFunctionTag*)
	{
#ifdef ES_DEATH_DIAGNOSTICS
		std::scoped_lock savingSnapshotLock(savingSnapshotMutex);
#endif
		auto player = RE::PlayerCharacter::GetSingleton();
		deathUnacknowledged.store(false);
		if (!player) return false;
		EntryWarnings::CancelPending();
		if (!(state.flags & kActive)) {
			savingBeforeProtection = CharGenFlagSet(CharGenFlag::kDisableSaving);
			state = {};
			state.flags = kActive;
			DeathTasks::queue.Push(DeathPresentation::EnsureOpen);
			if (killMove) state.previousKillMove = killMove->value;
			protectedPlayer.store(true);
			SetSavingBlocked(nullptr, true);
			++generation;
			logger::info("Death protection engaged: paired-idle and decapitation guards active, killmove selection {}",
				killMove ? "disabled" : "unchanged because the KillMove global is missing");
		}
		SuppressKillMove();
		if (state.flags & (kCollapsed | kPrepared)) return true;
		if (!player->Is3DLoaded() || Synced(player)) return false;
		auto process = player->GetActorRuntimeData().currentProcess;
		if (!process || !process->middleHigh) return false;
		CollapsePlayer(player, process);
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
		// A race switch has already ended the beast knockdown. Its remaining ragdoll cannot
		// settle as a held collapse; move preparation starts the human get-up instead.
		if (knock == RE::KNOCK_STATE_ENUM::kNormal && state.normalRace &&
			player->GetRace()->GetFormID() == state.normalRace && !(state.flags & kRevertedCollapse)) return true;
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
#ifdef ES_DEATH_DIAGNOSTICS
		logger::info("Settle sample: knock={}, ragdoll={}, speed={}, stable={}, floating={}, settled={}",
			static_cast<unsigned>(knock), ragdoll, motion, stable, floating, settled);
#endif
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
		ReleaseCollapse(player);
		if (state.normalRace && !(state.flags & kRevertedCollapse)) {
			auto process = player->GetActorRuntimeData().currentProcess;
			if (!process || !process->middleHigh) return false;
			// SetRace clears the beast knock state without get-up. Start the human graph's normal
			// get-up only after releasing paralysis, so the engine also leaves its bleedout camera.
			getUpEnded.store(false);
			player->AddAnimationGraphEventSink(&getUpSink);
			process->KnockExplosion(player, player->GetPosition(), 0.0F);
			state.flags |= kRevertedCollapse;
			logger::info("Transformation: requested zero-force human get-up after releasing paralysis");
		}
		state.flags |= kPrepared;
		logger::info("Move prepared{}: native paralysis released; ragdoll physics retained", force ? " after the respawn deadline" : "");
		return true;
	}
	bool RequestZeroForceGetUp(RE::StaticFunctionTag*)
	{
		auto player = RE::PlayerCharacter::GetSingleton();
		if (!player || !(state.flags & kActive)) return false;
		auto process = player->GetActorRuntimeData().currentProcess;
		if (!process || !process->middleHigh) return false;
		ReleaseCollapse(player);
		getUpEnded.store(false);
		player->AddAnimationGraphEventSink(&getUpSink);
		process->KnockExplosion(player, player->GetPosition(), 0.0F);
		state.flags |= kPrepared;
		logger::info("Forced arrival: requested zero-force knockdown get-up");
		return true;
	}


	bool FinishPlayerArrival(RE::StaticFunctionTag*)
	{
		auto player = RE::PlayerCharacter::GetSingleton();
		if (!player || !(state.flags & kPrepared) || !player->Is3DLoaded() || Synced(player)) return false;
		player->AddAnimationGraphEventSink(&getUpSink);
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
		auto camera = RE::PlayerCamera::GetSingleton();
		const bool normalCamera = camera && camera->currentState &&
			(camera->currentState->id == RE::CameraState::kFirstPerson || camera->currentState->id == RE::CameraState::kThirdPerson);
		const bool ready = !player->IsInWater() && !player->AsActorState()->IsSwimming() &&
			player->AsActorState()->GetKnockState() == RE::KNOCK_STATE_ENUM::kNormal && !player->IsInRagdollState() &&
			player->AsActorState()->GetLifeState() == RE::ACTOR_LIFE_STATE::kAlive &&
			player->AsActorValueOwner()->GetActorValue(RE::ActorValue::kParalysis) <= 0 && getUpEnded.load() && normalCamera;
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
		if (player->GetRace()->GetFormID() != state.normalRace) return false;
		auto quest = RE::TESForm::LookupByID<RE::TESQuest>(state.changeQuest);
		if (!quest) return false;
		if (Running(quest)) {
			if (revertPending || shutdownPending || !revertReturned) return false;
			shutdownPending = Dispatch(BoundScript(quest, ChangeScript(quest)), "Shutdown", true);
			return false;
		}
		// OnRaceSwitchComplete shuts down the owner before USSEP's post-SetRace wait returns.
		// The stopped quest, not that suspended stack's callback, releases transformation ownership.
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
#ifdef ES_DEATH_DIAGNOSTICS
		std::scoped_lock savingSnapshotLock(savingSnapshotMutex);
#endif
		if (!(state.flags & kActive)) return;
		deathUnacknowledged.store(false);
		if (auto player = RE::PlayerCharacter::GetSingleton()) ReleaseCollapse(player);
		if (!(state.flags & kKillMoveRestored)) RestoreKillMove("end or abort");
		const float previousKillMove = state.previousKillMove;
		state = {};
		state.previousKillMove = previousKillMove;
		protectedPlayer.store(false);
		ReleaseSavingBlock();
		++generation;
		revertPending = revertReturned = shutdownPending = false;
		sampledAt = {};
		logger::info("Death protection ended; restored only native-owned state");
	}

	void SetDeathArmed(RE::StaticFunctionTag*, bool armed) { deathArmed.store(armed && originalPlayerKill); }
	bool IsDeathPending(RE::StaticFunctionTag*) { return protectedPlayer.load(); }

	void DeliverVanillaDeath(RE::StaticFunctionTag*, std::int32_t expectedLoad)
	{
		if (expectedLoad != loadGeneration.load()) return;
		const auto token = generation;
		DeathTasks::queue.Push([token, expectedLoad] {
			if (expectedLoad != loadGeneration.load() || token != generation || !(state.flags & kActive)) return;
			auto player = RE::PlayerCharacter::GetSingleton();
			auto attacker = RE::TESForm::LookupByID<RE::Actor>(state.attacker);
			const auto damage = state.damage;
			EndDeathProtection(nullptr);
			DeathPresentation::Reset();
			if (player && originalPlayerKill) {
				if (auto process = player->GetActorRuntimeData().currentProcess) process->SetKillQueued(false);
				originalPlayerKill(player, attacker, damage, true, false);
			}
		});
	}

	struct ReloadKill
	{
		RE::TESQuest* quest{};
		std::uint16_t stage{};
		Clock::time_point stamped{};
	};
	std::array<ReloadKill, 3> reloadKills;

	class QuestStageSink final : public RE::BSTEventSink<RE::TESQuestStageEvent>
	{
		RE::BSEventNotifyControl ProcessEvent(const RE::TESQuestStageEvent* event, RE::BSTEventSource<RE::TESQuestStageEvent>*) override
		{
			if (event) {
				for (auto& entry : reloadKills) {
					if (entry.quest && entry.quest->GetFormID() == event->formID) {
						entry.stamped = entry.stage == event->stage ? Clock::now() : Clock::time_point{};
					}
				}
			}
			return RE::BSEventNotifyControl::kContinue;
		}
	} questStageSink;

	bool ConsumeReloadKill(RE::Actor* attacker)
	{
		if (!questReloadDeaths || attacker) return false;
		for (auto& entry : reloadKills) {
			if (entry.quest && entry.stamped != Clock::time_point{} && Clock::now() - entry.stamped < std::chrono::seconds(10)) {
				entry.stamped = {};
				logger::info("Passing through quest reload kill: {:08X} stage {}", entry.quest->GetFormID(), entry.stage);
				return true;
			}
		}
		return false;
	}

	void TakePlayerDeath(RE::PlayerCharacter* player, RE::Actor* attacker, float damage, bool sendEvent, bool ragdollInstant)
	{
		// AE's immortal byte immediately follows the CommonLib god-mode byte. This plugin only supports AE 1170.
		static REL::Relocation<std::uint8_t*> godMode{ RELOCATION_ID(517711, 404238) };
		auto setting = RE::INISettingCollection::GetSingleton()->GetSetting("bEssentialTakeNoDamage:Gameplay");
		const bool protectEssential = !setting || setting->GetBool();
		const bool playerSide = attacker && (attacker == player || attacker->IsPlayerTeammate());
		const bool otherOwner = protectEssential && !player->AsActorState()->IsReanimated() &&
			(player->IsEssential() || player->IsChild() || (player->IsProtected() && !playerSide));
		if (!deathArmed.load() || player->IsDead(false) || *(godMode.get() + 1) || otherOwner || ConsumeReloadKill(attacker)) {
			originalPlayerKill(player, attacker, damage, sendEvent, ragdollInstant);
			return;
		}
		if (auto process = player->GetActorRuntimeData().currentProcess) process->SetKillQueued(false);
		if (state.flags & kActive) return;
		BeginDeathProtection(nullptr);
		state.attacker = attacker ? attacker->GetFormID() : 0;
		state.damage = damage;
		acknowledgementDeadline = Clock::now() + std::chrono::seconds(10);
		deathUnacknowledged.store(true);
		auto data = RE::TESDataHandler::GetSingleton();
		auto quest = data ? data->LookupForm<RE::TESQuest>(0xDC56B, "Elder Souls - Death.esp") : nullptr;
		auto object = BoundScript(quest, "ElderSouls_DeathScript");
		auto vm = RE::BSScript::Internal::VirtualMachine::GetSingleton();
		RE::BSTSmartPointer<RE::BSScript::IStackCallbackFunctor> callback;
		std::unique_ptr<RE::BSScript::IFunctionArguments> arguments{ RE::MakeFunctionArguments() };
		const bool dispatched = vm && object && vm->DispatchMethodCall(object, "BeginDeath", arguments.get(), callback);
		logger::info("Player kill intercepted: attacker={:08X}, life={}, essential={}, dispatched={}", state.attacker,
			static_cast<int>(player->AsActorState()->GetLifeState()), player->IsEssential(), dispatched);
	}

	void QueuePlayerDeath(RE::PlayerCharacter* player, RE::Actor* attacker, float damage, bool sendEvent, bool ragdollInstant)
	{
		const auto expectedLoad = loadGeneration.load();
		DeathTasks::queue.Push([player, attacker = RE::NiPointer<RE::Actor>{ attacker }, damage, sendEvent, ragdollInstant, expectedLoad] {
			if (expectedLoad != loadGeneration.load() || player != RE::PlayerCharacter::GetSingleton()) return;
			TakePlayerDeath(player, attacker.get(), damage, sendEvent, ragdollInstant);
		});
	}

	using Decapitate = bool(RE::Actor*);
	Decapitate* originalDecapitate{};
	bool GuardDecapitation(RE::Actor* actor)
	{
		if ((protectedPlayer.load() || (deathArmed.load() && blockPlayerKillmoves)) && actor == RE::PlayerCharacter::GetSingleton()) {
			logger::info("Blocked decapitation of the player");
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

	std::uintptr_t EntryHook(std::uintptr_t address, std::span<const std::uint8_t> prefix)
	{
		auto& trampoline = SKSE::GetTrampoline();
		auto code = static_cast<std::uint8_t*>(trampoline.allocate(prefix.size() + 14));
		std::memcpy(code, prefix.data(), prefix.size());
		constexpr std::array<std::uint8_t, 6> jump{ 0xFF, 0x25, 0, 0, 0, 0 };
		std::memcpy(code + prefix.size(), jump.data(), jump.size());
		const auto continuation = address + prefix.size();
		std::memcpy(code + prefix.size() + jump.size(), &continuation, sizeof(continuation));
		return reinterpret_cast<std::uintptr_t>(code);
	}

	bool entryWarningsAvailable{};
	bool gameStarted{};
	std::array<bool, 4> hookNoticeShown{};

	void ShowHookNotices()
	{
		auto ui = RE::UI::GetSingleton();
		if (!gameStarted || !ui || !ui->IsMenuOpen(RE::HUDMenu::MENU_NAME)) return;
		const std::array available{ entryWarningsAvailable, originalIdle != nullptr, originalDecapitate != nullptr, originalPlayerKill != nullptr };
		constexpr std::array messages{
			"Elder Souls - Death: entry warnings unavailable on this game version.",
			"Elder Souls - Death: killmove protection unavailable on this game version.",
			"Elder Souls - Death: decapitation protection unavailable on this game version.",
			"Elder Souls - Death: death interception unavailable. Deaths will reload the last save."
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

	class DeathMenuSwallow final : public RE::MenuEventHandlerEx
	{
	public:
		bool CanProcess(RE::InputEvent* event) override
		{
			if (!protectedPlayer.load() || !event) return false;
			auto button = event->AsButtonEvent();
			if (!button) return false;
			const auto& name = button->QUserEvent();
			return name == "Journal" || name == "Tween Menu";
		}

		bool ProcessButton(RE::ButtonEvent* event) override
		{
			if (event && event->Value() > 0 && event->HeldDuration() == 0) {
				logger::info("Swallowed {} input during death protection", event->QUserEvent().c_str());
			}
			return true;
		}
	} deathMenuSwallow;

	void InstallMenuSwallow()
	{
		auto controls = RE::MenuControls::GetSingleton();
		if (!controls) return;
		auto handler = deathMenuSwallow.Handler();
		controls->RegisterHandler(handler);
		DeathTasks::queue.Push([handler] {
			auto controls = RE::MenuControls::GetSingleton();
			if (!controls) return;
			auto& handlers = controls->handlers;
			for (std::uint32_t i = 1; i < handlers.size(); ++i) {
				if (handlers[i] == handler) {
					std::swap(handlers[0], handlers[i]);
					break;
				}
			}
			logger::info("Death menu swallow registered; it acts only while death protection is active");
		});
	}

	class HookNoticeSink final : public RE::BSTEventSink<RE::MenuOpenCloseEvent>
	{
		RE::BSEventNotifyControl ProcessEvent(const RE::MenuOpenCloseEvent* event, RE::BSTEventSource<RE::MenuOpenCloseEvent>*) override
		{
			NoteRecoveryPause();
			if (event && event->opening && protectedPlayer.load() &&
				(event->menuName == RE::JournalMenu::MENU_NAME || event->menuName == RE::TweenMenu::MENU_NAME)) {
				RE::BSFixedString name = event->menuName;
				logger::info("Closed {} opened during death protection", name.c_str());
				DeathTasks::queue.Push([name] {
					if (protectedPlayer.load()) {
						RE::UIMessageQueue::GetSingleton()->AddMessage(name, RE::UI_MESSAGE_TYPE::kHide, nullptr);
					}
				});
			}
			if (event && event->opening && event->menuName == RE::HUDMenu::MENU_NAME) {
				DeathTasks::queue.Push(ShowHookNotices);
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
	void VerifiedHook(std::uintptr_t address, std::span<const std::uint8_t> prefix, T* hook, T*& original, const char* feature)
	{
		if (!address) return;
		auto found = std::span{ reinterpret_cast<const std::uint8_t*>(address), prefix.size() };
		if (std::memcmp(found.data(), prefix.data(), prefix.size())) {
			logger::error("{} hook disabled: expected [{}], found [{}]", feature, HexBytes(prefix), HexBytes(found));
			return;
		}
		try {
			original = reinterpret_cast<T*>(EntryHook(address, prefix));
			SKSE::GetTrampoline().write_branch<5>(address, hook);
			if (prefix.size() > 5) REL::safe_fill(address + 5, 0x90, prefix.size() - 5);
		} catch (const std::exception& error) {
			logger::error("{} hook installation failed: {}; expected [{}], found [{}]", feature, error.what(), HexBytes(prefix), HexBytes(found));
			original = nullptr;
		}
	}

	void InstallHooks()
	{
		const std::tuple playerSlot{ RELOCATION_ID(261916, 208040), 0x10E, 0x10E };
		REL::Relocation<std::uintptr_t> table{ std::get<0>(playerSlot) };
		// es-audit: ae-only 40733+0xEC calls 37896
		const auto killAddress = AddressesOf(std::array{ REL::ID(40733).id(), REL::ID(37896).id() });
		const auto found = *reinterpret_cast<std::uintptr_t*>(table.address() + 0x10E * sizeof(void*));
		if (killAddress[0] && found) {
			logger::info("Player KillImpl slot: found={:X}, expected={:X}, chaining={}", found, killAddress[0], found != killAddress[0]);
			originalPlayerKill = reinterpret_cast<PlayerKill*>(table.write_vfunc(0x10E, QueuePlayerDeath));
		}
		const auto addresses = AddressesOf(std::array{ RELOCATION_ID(36631, 37639).id(), RELOCATION_ID(38290, 39256).id(),
			REL::ID(40548).id(), REL::ID(19796).id() });  // es-audit: ae-only 40548+0x10D calls 19796
		constexpr std::array<std::uint8_t, 6> decapitatePrefix{ 0x40, 0x53, 0x48, 0x83, 0xEC, 0x40 };
		constexpr std::array<std::uint8_t, 5> idlePrefix{ 0x44, 0x89, 0x44, 0x24, 0x18 };
		VerifiedHook(addresses[0], decapitatePrefix, GuardDecapitation, originalDecapitate, "Decapitation protection");
		VerifiedHook(addresses[1], idlePrefix, GuardIdle, originalIdle, "Killmove protection");
		try {
			entryWarningsAvailable = EntryWarnings::Install(addresses[2], addresses[3]);
		} catch (const std::exception& error) {
			logger::error("Entry warning hook installation failed: {}", error.what());
		}
	}

	void Reset(SKSE::SerializationInterface*)
	{
#ifdef ES_DEATH_DIAGNOSTICS
		std::scoped_lock savingSnapshotLock(savingSnapshotMutex);
#endif
		loadGeneration.store(static_cast<std::int32_t>((static_cast<std::uint32_t>(loadGeneration.load()) + 1U) & 0x7FFFFFFFU));
		if ((state.flags & kActive) && !(state.flags & kKillMoveRestored)) RestoreKillMove("discarding previous game");
		const float previousKillMove = state.previousKillMove;
		state = {};
		state.previousKillMove = previousKillMove;
		protectedPlayer.store(false);
		ReleaseSavingBlock();
		deathArmed.store(false);
		deathUnacknowledged.store(false);
		discardedDeathRecord = false;
		for (auto& entry : reloadKills) entry.stamped = {};
		DeathPresentation::Reset();
		++generation;
		revertPending = revertReturned = shutdownPending = killMoveSuppressed = false;
		getUpEnded.store(false);
		sampledAt = {};
		EntryWarnings::Reset();
		activatedBed.reset();
	}

	void Save(SKSE::SerializationInterface* serial)
	{
		++savesWritten;
#ifdef ES_DEATH_DIAGNOSTICS
		logger::info("Native save callback: flags={}, savingBlocked={}, protected={}",
			state.flags, CharGenFlagSet(CharGenFlag::kDisableSaving), protectedPlayer.load());
#endif
		if (!serial->WriteRecord(kRecord, kRecordVersion, state)) logger::error("Cannot save native death ownership state");
		EntryWarnings::Save(serial);
	}

	void Load(SKSE::SerializationInterface* serial)
	{
#ifdef ES_DEATH_DIAGNOSTICS
		std::scoped_lock savingSnapshotLock(savingSnapshotMutex);
#endif
		std::uint32_t type, version, length;
		while (serial->GetNextRecordInfo(type, version, length)) {
			if (EntryWarnings::LoadRecord(serial, type, version, length)) continue;
			if (type != kRecord) continue;
			if (version != kRecordVersion) {
				discardedDeathRecord = true;
				logger::warn("Discarded unsupported death record version {} ({} bytes)", version, length);
				continue;
			}
			SavedState saved{};
			const auto ownedBytes = static_cast<std::uint32_t>(sizeof(saved));
			if (length < ownedBytes || serial->ReadRecordData(&saved, ownedBytes) != ownedBytes) continue;
			state = saved;
			if (state.normalRace && !serial->ResolveFormID(state.normalRace, state.normalRace)) state.normalRace = 0xFFFFFFFF;
			if (state.changeQuest && !serial->ResolveFormID(state.changeQuest, state.changeQuest)) state.changeQuest = 0xFFFFFFFF;
			if (state.attacker && !serial->ResolveFormID(state.attacker, state.attacker)) state.attacker = 0;
			if (state.flags & kActive) DeathPresentation::HoldBlack();
			protectedPlayer.store((state.flags & kActive) != 0);
			// A revert dispatched before the save cannot call back after it; the race check decides instead.
			revertReturned = state.normalRace != 0;
			revertPending = shutdownPending = false;
			logger::info("Restored native death state: flags={}, normal race={:08X}", state.flags, state.normalRace);
		}
	}

#ifdef ES_DEATH_DIAGNOSTICS
	std::atomic<std::uint32_t> probePlayerDyingEvents{}, probePlayerDeathEvents{}, probeTotalDeathEvents{};

	class DeathEventProbe final : public RE::BSTEventSink<RE::TESDeathEvent>
	{
		RE::BSEventNotifyControl ProcessEvent(const RE::TESDeathEvent* event, RE::BSTEventSource<RE::TESDeathEvent>*) override
		{
			if (event) {
				if (event->dead) ++probeTotalDeathEvents;
				if (event->actorDying && event->actorDying->GetFormID() == 0x14) {
					if (event->dead) ++probePlayerDeathEvents;
					else ++probePlayerDyingEvents;
				}
			}
			return RE::BSEventNotifyControl::kContinue;
		}
	} deathEventProbe;

	bool RecoveryProbe(RE::StaticFunctionTag*, bool removeRagdoll, bool releaseCollapse)
	{
		auto player = RE::PlayerCharacter::GetSingleton();
		if (!player) return false;
		if (removeRagdoll) {
			RE::BSTSmartPointer<RE::BSAnimationGraphManager> manager;
			if (!player->GetAnimationGraphManager(manager) || !manager) return false;
			RE::BSSpinLockGuard lock(manager->GetRuntimeData().updateLock);
			for (const auto& graph : manager->graphs) {
				if (graph) graph->RemoveRagdollFromWorld();
			}
		}
		if (releaseCollapse) ReleaseCollapse(player);
		return true;
	}

	std::int32_t QueuePresentationProbe(RE::StaticFunctionTag*, std::int32_t requestedCamera)
	{
		const auto request = ++nextProbeRequest;
		DeathTasks::queue.Push([request, requestedCamera] {
			auto camera = RE::PlayerCamera::GetSingleton();
			const auto before = camera && camera->currentState ? static_cast<int>(camera->currentState->id) : -1;
			if (camera && (requestedCamera == 0 || requestedCamera == 9)) {
				camera->SetState(camera->GetRuntimeData().cameraStates[requestedCamera].get());
			}
			const auto after = camera && camera->currentState ? static_cast<int>(camera->currentState->id) : -1;
			std::string result = std::format("{{\"request\":{},\"cameraBefore\":{},\"cameraAfter\":{},\"modifiers\":[", request, before, after);
			bool comma = false;
			if (auto tes = RE::TES::GetSingleton()) {
				for (const auto& instance : tes->activeImageSpaceModifiers) {
					if (!instance) continue;
					auto form = instance->IsForm();
					if (comma) result += ",";
					result += std::format("{{\"form\":{},\"strength\":{},\"age\":{},\"flags\":{}}}",
						form && form->imod ? form->imod->GetFormID() : 0, instance->strength, instance->age, instance->flags);
					comma = true;
				}
			}
			auto manager = RE::ImageSpaceManager::GetSingleton();
			const auto& data = manager->GetImageSpaceData();
			result += std::format("],\"fadeAmount\":{},\"modAmount\":{},\"art\":[",
				data.modData.data[RE::ImageSpaceModData::kFadeAmount], data.modAmount);
			comma = false;
			if (auto lists = RE::ProcessLists::GetSingleton()) {
				lists->ForEachMagicTempEffect([&](RE::BSTempEffect* effect) {
					if (auto model = effect ? effect->As<RE::ModelReferenceEffect>() : nullptr) {
						if (model->artObject && (model->artObject->GetFormID() & 0xFFFFFF) == 0xD63) {
							auto target = model->target.get();
							auto art = model->artObject3D.get();
							if (comma) result += ",";
							result += std::format("{{\"form\":{},\"target\":{},\"attached\":{},\"thirdPerson\":{},\"finished\":{},\"loaded3D\":{},\"age\":{}}}",
								model->artObject->GetFormID(), target ? target->GetFormID() : 0,
								model->flags.any(RE::ModelReferenceEffect::Flags::kAttached),
								model->flags.any(RE::ModelReferenceEffect::Flags::kThirdPerson), model->finished, art != nullptr, model->age);
							comma = true;
						}
					}
					return RE::BSContainer::ForEachResult::kContinue;
				});
			}
			result += "]}";
			std::lock_guard lock(probeResultMutex);
			probeResultRequest = request;
			probeResult = std::move(result);
		});
		return request;
	}

	// Read-only diagnostic used by the respawn probe. Missing graph variables are null, not false.
	std::string RecoverySnapshot(RE::StaticFunctionTag*)
	{
		auto player = RE::PlayerCharacter::GetSingleton();
		if (!player) return "{}";
		bool savingActive, savingBlocked;
		{
			std::scoped_lock lock(savingSnapshotMutex);
			savingActive = protectedPlayer.load();
			savingBlocked = IsSavingBlocked(nullptr);
		}
		auto actorState = player->AsActorState();
		auto process = player->GetActorRuntimeData().currentProcess;
		auto cell = player->GetParentCell();
		std::string result = std::format(
			"{{\"knock\":{},\"life\":{},\"bleedout\":{},\"paralysis\":{},\"ragdoll\":{},\"process\":{},\"cell\":{},\"flags\":{},\"savingActive\":{},\"savingBlocked\":{},\"graph\":{{",
			static_cast<unsigned>(actorState->GetKnockState()), static_cast<unsigned>(actorState->GetLifeState()),
			actorState->IsBleedingOut(), player->AsActorValueOwner()->GetActorValue(RE::ActorValue::kParalysis),
			player->IsInRagdollState(), process ? static_cast<int>(process->processLevel.underlying()) : -1,
			cell ? cell->GetFormID() : 0, state.flags, savingActive, savingBlocked);
		for (const auto name : { "bAnimationDriven", "bHumanoidFootIKDisable", "bIsSynced", "bInJumpState", "bIsSwimming",
			"IsBleedingOut", "IsParalyzed", "bAllowRotation", "bMotionDriven", "bDisableGetUp" }) {
			bool value{};
			const bool found = player->GetGraphVariableBool(name, value);
			result += std::format("\"{}\":{},", name, found ? (value ? "true" : "false") : "null");
		}
		std::int32_t getUp{};
		const bool found = player->GetGraphVariableInt("iGetUpType", getUp);
		result += std::format("\"iGetUpType\":{}}},\"playerDyingEvents\":{},\"playerDeathEvents\":{},\"totalDeathEvents\":{},\"graphs\":[",
			found ? std::to_string(getUp) : "null", probePlayerDyingEvents.load(), probePlayerDeathEvents.load(), probeTotalDeathEvents.load());
		RE::BSTSmartPointer<RE::BSAnimationGraphManager> manager;
		if (player->GetAnimationGraphManager(manager) && manager) {
			RE::BSSpinLockGuard lock(manager->GetRuntimeData().updateLock);
			bool comma = false;
			for (const auto& graph : manager->graphs) {
				if (!graph) continue;
				if (comma) result += ",";
				result += std::format("{{\"ragdoll\":{},\"world\":{}}}", graph->HasRagdoll(), graph->physicsWorld != nullptr);
				comma = true;
			}
		}
		return result + "]}";
	}

	bool TryPairedIdle(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString idleName, RE::TESObjectREFR* target)
	{
		auto idle = RE::TESForm::LookupByEditorID<RE::TESIdleForm>(idleName.c_str());
		auto process = actor ? actor->GetActorRuntimeData().currentProcess : nullptr;
		if (!idle || !process) return false;
		return process->SetupSpecialIdle(actor, RE::DEFAULT_OBJECT::kActionIdle, idle, true, false, target);
	}

	bool TryDecapitate(RE::StaticFunctionTag*, RE::Actor* actor)
	{
		return actor && actor->Decapitate();
	}

#endif

	bool Register(RE::BSScript::IVirtualMachine* vm)
	{
#ifdef ES_DEATH_DIAGNOSTICS
		vm->RegisterFunction("RecoverySnapshot", kScript, RecoverySnapshot);
		vm->RegisterFunction("RecoveryProbe", kScript, RecoveryProbe);
		vm->RegisterFunction("QueuePresentationProbe", kScript, QueuePresentationProbe);
		vm->RegisterFunction("ReadPresentationProbe", kScript, ReadPresentationProbe);
		vm->RegisterFunction("TryPairedIdle", kScript, TryPairedIdle);
		vm->RegisterFunction("TryDecapitate", kScript, TryDecapitate);
#endif
		vm->RegisterFunction("BeginDeathProtection", kScript, BeginDeathProtection);
		vm->RegisterFunction("EndDeathProtection", kScript, EndDeathProtection);
		vm->RegisterFunction("SetDeathArmed", kScript, SetDeathArmed);
		vm->RegisterFunction("IsDeathPending", kScript, IsDeathPending);
		vm->RegisterFunction("WasDeathStateDiscarded", kScript, WasDeathStateDiscarded);
		vm->RegisterFunction("DeliverVanillaDeath", kScript, DeliverVanillaDeath);
		DeathPresentation::Register(vm);
		vm->RegisterFunction("IsPlayerRagdollSettled", kScript, IsPlayerRagdollSettled);
		vm->RegisterFunction("CanUseOwnedBed", kScript, CanUseOwnedBed);
		vm->RegisterFunction("LastActivatedBed", kScript, LastActivatedBed);
		vm->RegisterFunction("RevertPlayerTransformation", kScript, RevertPlayerTransformation);
		vm->RegisterFunction("IsPlayerTransformationReverted", kScript, IsPlayerTransformationReverted);
		vm->RegisterFunction("PreparePlayerForMove", kScript, PreparePlayerForMove);
		vm->RegisterFunction("IsPlayerTransformationActive", kScript, IsPlayerTransformationActive);
		vm->RegisterFunction("FinishPlayerArrival", kScript, FinishPlayerArrival);
		vm->RegisterFunction("RequestZeroForceGetUp", kScript, RequestZeroForceGetUp);
		vm->RegisterFunction("RecoverySeconds", kScript, RecoverySeconds);
		vm->RegisterFunction("SaveGateSample", kScript, SaveGateSample);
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
		StageConfirms::Register(vm);
		return true;
	}
}

bool DeathPresentation::OwnsDeath() { return protectedPlayer.load(); }

void DeathPresentation::UpdateOwnership()
{
	NoteRecoveryPause();
#ifdef ES_DEATH_DIAGNOSTICS
	static std::uint64_t previous = ~0ULL;
	if (auto player = RE::PlayerCharacter::GetSingleton(); player && protectedPlayer.load()) {
		auto camera = RE::PlayerCamera::GetSingleton();
		const auto cameraState = camera && camera->currentState ? static_cast<unsigned>(camera->currentState->id) : 0xFFU;
		const auto race = player->GetRace() ? player->GetRace()->GetFormID() : 0;
		const auto knock = static_cast<unsigned>(player->AsActorState()->GetKnockState());
		const auto sample = std::uint64_t(race) << 16 | cameraState << 8 | knock;
		if (sample != previous) {
			previous = sample;
			logger::info("Recovery camera transition: camera={}, race={:08X}, knock={}, ragdoll={}, life={}, flags={}",
				cameraState, race, knock, player->IsInRagdollState(), static_cast<unsigned>(player->AsActorState()->GetLifeState()), state.flags);
		}
	} else {
		previous = ~0ULL;
	}
#endif
	if (deathUnacknowledged.load() && Clock::now() >= acknowledgementDeadline && deathUnacknowledged.exchange(false)) {
		logger::error("Taken player death was not acknowledged; delivering vanilla death");
		DeliverVanillaDeath(nullptr, loadGeneration.load());
	}
}

SKSEPluginLoad(const SKSE::LoadInterface* skse)
{
	SKSE::Init(skse, { .logName = "ElderSoulsDeath", .trampoline = true, .trampolineSize = 1024 });
	if (REL::Module::get().version() < SKSE::RUNTIME_SSE_1_6_1170) return false;
	if (!ES::InstallMainUpdate([] {
		DeathTasks::queue.Drain([](auto& task) { task(); });
	})) return false;
	InstallHooks();
	LoadSettings();
	auto serial = SKSE::GetSerializationInterface();
	serial->SetUniqueID(kRecord);
	serial->SetSaveCallback(Save);
	serial->SetLoadCallback(Load);
	serial->SetRevertCallback(Reset);
	SKSE::GetMessagingInterface()->RegisterListener([](SKSE::MessagingInterface::Message* message) {
		if (message->type == SKSE::MessagingInterface::kDataLoaded) {
			EntryWarnings::DataLoaded(entryWarningsAvailable);
			InstallMenuSwallow();
			RE::UI::GetSingleton()->AddEventSink<RE::MenuOpenCloseEvent>(&hookNoticeSink);
			RE::ScriptEventSourceHolder::GetSingleton()->AddEventSink<RE::TESActivateEvent>(&bedActivationSink);
			DeathPresentation::Install();
			auto data = RE::TESDataHandler::GetSingleton();
			auto paladin = data->LookupForm<RE::TESQuest>(0x241C, "PaladinArtifactsAndArmor.esp");
			reloadKills = { ReloadKill{ paladin, 200 }, ReloadKill{ paladin, 202 },
				ReloadKill{ data->LookupForm<RE::TESQuest>(0x9E68, "Vigilant.esm"), 999 } };
			RE::ScriptEventSourceHolder::GetSingleton()->AddEventSink<RE::TESQuestStageEvent>(&questStageSink);
#ifdef ES_DEATH_DIAGNOSTICS
			RE::ScriptEventSourceHolder::GetSingleton()->AddEventSink<RE::TESDeathEvent>(&deathEventProbe);
#endif
			killMove = RE::TESForm::LookupByEditorID<RE::TESGlobal>("KillMove");
			if (killMove) initialKillMove = killMove->value;
			logger::info("Native death bridge loaded: KillMove global={:08X}", killMove ? killMove->GetFormID() : 0);
		} else if (message->type == SKSE::MessagingInterface::kPostLoadGame && discardedDeathRecord && killMove) {
			killMove->value = state.previousKillMove = initialKillMove;
			killMoveSuppressed = false;
			logger::info("Restored startup KillMove={} after discarding an unsupported death record", initialKillMove);
		} else if (message->type == SKSE::MessagingInterface::kPostLoadGame && (state.flags & kActive) &&
			!(state.flags & kKillMoveRestored) && killMove) {
			killMove->value = state.previousKillMove;
			killMoveSuppressed = false;
			logger::info("Restored pre-protection KillMove={} from a save with an unfinished respawn; the resumed respawn suppresses it again",
				state.previousKillMove);
		}
		if (message->type == SKSE::MessagingInterface::kPreLoadGame || message->type == SKSE::MessagingInterface::kNewGame) {
			gameStarted = false;
			deathArmed.store(false);
			deathUnacknowledged.store(false);
			for (auto& entry : reloadKills) entry.stamped = {};
			EntryWarnings::Reset();
		}
		if (message->type == SKSE::MessagingInterface::kPostLoadGame || message->type == SKSE::MessagingInterface::kNewGame) {
			gameStarted = true;
			DeathTasks::queue.Push(DeathPresentation::EnsureOpen);
			if (entryWarningsAvailable) EntryWarnings::WorldLoaded();
			DeathTasks::queue.Push(ShowHookNotices);
		}
	});
	return SKSE::GetPapyrusInterface()->Register(Register);
}
