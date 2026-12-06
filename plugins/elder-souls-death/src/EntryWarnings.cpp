#include "EntryWarnings.h"
#include "PackLoader.h"
#include "SkillSettings.h"
#include "DomainIndex.h"
#include "StartGate.h"
#include "PolicyEval.h"
#include "DungeonKeywords.h"
#include "QuestRunning.h"
#include "StageConfirms.h"
#include "MainThreadQueue.h"

#include <SimpleIni.h>
#include <algorithm>
#include <array>
#include <atomic>
#include <charconv>
#include <chrono>
#include <cstring>
#include <functional>
#include <memory>
#include <mutex>
#include <optional>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <variant>
#include <vector>

namespace EntryWarnings
{
	namespace
	{
		using Clock = std::chrono::steady_clock;
		using ScriptObject = RE::BSTSmartPointer<RE::BSScript::Object>;
		constexpr auto kEntryTimeout = std::chrono::seconds(3);
		enum class ShaderKind : std::uint8_t { Door, Portal, Book, Precursor };

		struct Destination { RE::NiPointer<RE::TESObjectREFR> reference; bool prospective; bool gate{}; };
		struct LoadedGate
		{
			RE::ObjectRefHandle destination;
			bool prospective;
			RE::TESQuest* quest;
			std::int32_t firstStage, endStage;
			bool intercept;
			ShaderKind shader;
		};
		enum class EntryPhase { Querying, Confirming, PromptClaimed, Accepted, Resuming };
		struct PickEntry
		{
			RE::TESBoundObject* object;
			std::int32_t count;
			std::uint8_t argument;
			bool defaultOnly;
		};
		struct AutomaticEntry
		{
			RE::FormID playerWorld;
			RE::ObjectRefHandle destination;
		};
		struct PendingEntry
		{
			RE::ObjectRefHandle trigger;
			RE::FormID playerCell;
			RE::NiPoint3 playerPosition;
			std::variant<PickEntry, AutomaticEntry> continuation;
			std::int32_t request;
			std::uint64_t game;
			std::uint64_t cancellation;
			EntryPhase phase{ EntryPhase::Querying };
			Clock::time_point started{ Clock::now() };
		};
		struct EntryVisual
		{
			RE::ObjectRefHandle reference;
			RE::NiPointer<RE::ShaderReferenceEffect> effect;
			std::uint64_t query{};
		};
		using Activate = bool(RE::TESObjectREFR*, RE::TESObjectREFR*, std::uint8_t, RE::TESBoundObject*, std::int32_t, bool);
		Activate* originalActivate{};
		using DistanceCallback = void(RE::NiAVObject*, std::int32_t, bool);
		DistanceCallback* automaticCallback{};
		struct ReplayIdentity
		{
			RE::ObjectRefHandle door;
			std::uint64_t game;
			std::uint64_t cancellation;
			std::int32_t request;
		};
		thread_local std::optional<ReplayIdentity> replay;
		ES::MainThreadQueue<std::function<void()>> mainTasks;
		std::atomic_uint32_t mainThread{};
		std::optional<PendingEntry> pending;
		std::mutex pendingLock;
		struct AutomaticDoor
		{
			RE::ObjectRefHandle door;
			std::uint64_t game;
		};
		std::unordered_map<RE::FormID, AutomaticDoor> automaticDoors;
		std::mutex automaticLock;
		std::unordered_map<RE::FormID, LoadedGate> gates;
		DomainIndex domainIndex;
		std::unordered_set<RE::FormID> flagAllowlist;
		std::vector<PackLoader::StartGate> startGates;
		std::unordered_map<RE::FormID, RE::FormID> shaderOverrides;
		// Keep engine smart pointers out of static destruction after the game has shut down.
		auto& visuals = *new std::unordered_map<RE::FormID, EntryVisual>;
		std::atomic_uint64_t epoch{};
		std::uint64_t querySequence{};
		std::uint32_t requestSequence{};
		std::atomic_uint64_t entryCancellation{};
		std::array<RE::FormID, 4> shaders{ 0x3B6CB, 0x1C858, 0x64D67, 0x54223 };
		std::int32_t shaderCandidate{ -1 };

		ScriptObject Controller()
		{
			ScriptObject object;
			auto data = RE::TESDataHandler::GetSingleton();
			auto vm = RE::BSScript::Internal::VirtualMachine::GetSingleton();
			auto quest = data ? data->LookupForm<RE::TESQuest>(0xDC56B, "Elder Souls - Death.esp") : nullptr;
			if (quest && vm) {
				auto handle = vm->GetObjectHandlePolicy()->GetHandleForObject(quest->GetFormType(), quest);
				vm->FindBoundObject(handle, "ElderSouls_DeathScript", object);
			}
			return object;
		}

		std::optional<RE::FormID> ReadForm(std::string_view value)
		{
			if (value == "0") return 0;
			const auto separator = value.rfind(':');
			if (separator == value.npos) return std::nullopt;
			auto number = value.substr(separator + 1);
			if (number.starts_with("0x")) number.remove_prefix(2);
			RE::FormID local{};
			const auto parsed = std::from_chars(number.data(), number.data() + number.size(), local, 16);
			if (parsed.ec != std::errc{} || parsed.ptr != number.data() + number.size()) return std::nullopt;
			const std::string plugin{ value.substr(0, separator) };
			auto form = RE::TESDataHandler::GetSingleton()->LookupForm(local, plugin);
			return form ? std::optional{ form->GetFormID() } : std::nullopt;
		}

		void LoadShaderSettings()
		{
			CSimpleIniA ini;
			ini.SetUnicode();
			ini.LoadFile("Data/SKSE/Plugins/ElderSoulsDeath.ini");
			constexpr std::array names{ "Door", "Portal", "Book", "Precursor" };
			for (std::size_t i = 0; i < names.size(); ++i) {
				const auto value = ini.GetValue("EntryShaders", names[i]);
				if (!value) continue;
				const auto id = ReadForm(value);
				if (id && (!*id || RE::TESForm::LookupByID<RE::TESEffectShader>(*id))) shaders[i] = *id;
				else logger::error("Invalid entry shader {}={}", names[i], value);
			}
			CSimpleIniA::TNamesDepend keys;
			ini.GetAllKeys("EntryShaderOverrides", keys);
			for (const auto& key : keys) {
				const auto reference = ReadForm(key.pItem);
				const auto shader = ReadForm(ini.GetValue("EntryShaderOverrides", key.pItem, ""));
				if (reference && *reference && shader && (!*shader || RE::TESForm::LookupByID<RE::TESEffectShader>(*shader))) {
					shaderOverrides[*reference] = *shader;
				} else logger::error("Invalid entry shader override {}", key.pItem);
			}
		}

		bool Candidate(RE::TESObjectREFR* reference)
		{
			auto base = reference->GetBaseObject();
			return reference->extraList.HasType<RE::ExtraTeleport>() || gates.contains(reference->GetFormID()) ||
				(base && gates.contains(base->GetFormID()));
		}

		Destination TeleportDestination(RE::TESObjectREFR* reference)
		{
			auto teleport = reference->extraList.GetByType<RE::ExtraTeleport>();
			return teleport && teleport->teleportData ? Destination{ teleport->teleportData->linkedDoor.get(), false } : Destination{};
		}

		Destination Resolve(RE::TESObjectREFR* reference, bool activation = true)
		{
			if (!reference) return {};
			auto ordinary = TeleportDestination(reference);
			auto found = gates.find(reference->GetFormID());
			auto base = reference->GetBaseObject();
			if (found == gates.end() && base) found = gates.find(base->GetFormID());
			if (found == gates.end()) return ordinary;
			const auto& gate = found->second;
			if (activation && !gate.intercept) return ordinary;
			if (gate.quest) {
				const auto stage = gate.quest->GetCurrentStageID();
				if (stage < gate.firstStage || stage >= gate.endStage) return ordinary;
			}
			return { gate.destination.get(), gate.prospective, true };
		}

		void AppendLocations(DomainPlace& place, RE::BGSLocation* location)
		{
			for (int depth = 0; location && depth < 32; ++depth, location = location->parentLoc) {
				place.locations.push_back(location->GetFormID());
			}
		}

		DomainPlace PlaceOf(RE::TESObjectREFR* reference)
		{
			DomainPlace place;
			if (auto cell = reference->GetParentCell()) place.cell = cell->GetFormID();
			if (auto world = reference->GetWorldspace()) place.world = world->GetFormID();
			AppendLocations(place, reference->GetCurrentLocation());
			return place;
		}

		// Only gates and destinations inside a realm domain's cells, worlds or locations can need a warning. The cell's own
		// location chain also counts, so every door DomainsAt places in a domain reaches Papyrus.
		bool MayEnterDomain(const Destination& destination)
		{
			if (destination.gate) return true;
			auto place = PlaceOf(destination.reference.get());
			if (auto cell = destination.reference->GetParentCell()) AppendLocations(place, cell->GetLocation());
			return domainIndex.Contains(place);
		}

		void TrackAutomaticDoor(RE::TESObjectREFR* reference)
		{
			auto base = reference->GetBaseObject();
			if (!base || !base->Is(RE::FormType::Door)) return;
			auto destination = TeleportDestination(reference);
			auto gate = gates.find(reference->GetFormID());
			if (gate == gates.end()) gate = gates.find(base->GetFormID());
			const bool intercept = gate != gates.end() && gate->second.intercept;
			if (!destination.reference || (!intercept && !MayEnterDomain(destination))) return;
			const AutomaticDoor door{ reference->CreateRefHandle(), epoch.load() };
			std::scoped_lock lock(automaticLock);
			automaticDoors.insert_or_assign(reference->GetFormID(), door);
		}

		// Every domain that contains the place, in the generated policy's priority order.
		std::vector<std::int32_t> DomainsAt(RE::StaticFunctionTag*, RE::TESObjectREFR* place)
		{
			return place ? domainIndex.At(PlaceOf(place)) : std::vector<std::int32_t>{};
		}

		bool IsWorldFastTravelBlocked(RE::StaticFunctionTag*, RE::TESWorldSpace* world)
		{
			return world && !flagAllowlist.contains(world->GetFormID()) && world->flags.any(RE::TESWorldSpace::Flag::kCantFastTravel);
		}

		// FormList.GetAt for the realm policy's form pool, which no script changes: the plugin's own entries.
		RE::TESForm* FormAt(RE::StaticFunctionTag*, RE::BGSListForm* list, std::int32_t index)
		{
			return list && index >= 0 && static_cast<std::uint32_t>(index) < list->forms.size() ? list->forms[index] : nullptr;
		}

		void Stop(EntryVisual& visual)
		{
			if (visual.effect) visual.effect->finished = true;
			visual.effect.reset();
		}

		RE::FormID ShaderFor(RE::TESObjectREFR* reference)
		{
			if (shaderCandidate >= 0) return shaders[shaderCandidate];
			if (auto found = shaderOverrides.find(reference->GetFormID()); found != shaderOverrides.end()) return found->second;
			auto base = reference->GetBaseObject();
			auto found = gates.find(reference->GetFormID());
			if (found == gates.end() && base) found = gates.find(base->GetFormID());
			if (found != gates.end()) return shaders[static_cast<std::size_t>(found->second.shader)];
			if (base && base->Is(RE::FormType::Door)) return shaders[0];
			if (base && base->Is(RE::FormType::Book)) return shaders[2];
			if (base && base->Is(RE::FormType::Activator)) return shaders[1];
			return shaders[3];
		}

		class EntryShaderController final : public RE::ReferenceEffectController
		{
		public:
			EntryShaderController(RE::ObjectRefHandle target, RE::TESEffectShader* shader) : target(target), shader(shader) {}
			RE::TESObjectREFR* GetTargetReference() override { return target.get().get(); }
			RE::BGSArtObject* GetHitEffectArt() override { return nullptr; }
			RE::TESEffectShader* GetHitEffectShader() override { return shader; }
			bool GetManagerHandlesSaveLoad() override { return false; }
			bool GetClearWhenCellIsUnloaded() override { return true; }
			bool GetUseSourcePosition() override { return false; }
		private:
			RE::ObjectRefHandle target;
			RE::TESEffectShader* shader;
		};

		struct EntryContext
		{
			RE::NiPointer<RE::TESObjectREFR> reference;
			RE::PlayerCharacter* player;
			RE::NiPointer<RE::NiAVObject> node;
		};

		std::optional<EntryContext> ContextOf(const PendingEntry& entry)
		{
			if (entry.game != epoch.load() || entry.cancellation != entryCancellation.load()) return std::nullopt;
			auto reference = entry.trigger.get();
			auto player = RE::PlayerCharacter::GetSingleton();
			if (!reference || !player || !player->GetParentCell() || player->IsDead() ||
				reference->IsDisabled() || reference->IsDeleted()) return std::nullopt;
			RE::NiPointer<RE::NiAVObject> node;
			if (auto automatic = std::get_if<AutomaticEntry>(&entry.continuation)) {
				const auto world = player->GetWorldspace();
				const bool sameContext = automatic->playerWorld ? world && world->GetFormID() == automatic->playerWorld :
					!world && player->GetParentCell()->GetFormID() == entry.playerCell;
				auto destination = TeleportDestination(reference.get());
				node.reset(reference->Get3D());
				if (!sameContext || !node || !destination.reference ||
					destination.reference->CreateRefHandle() != automatic->destination ||
					player->GetPosition().GetDistance(node->world.translate) > 384.0F) return std::nullopt;
			} else if (player->GetParentCell()->GetFormID() != entry.playerCell ||
				player->GetPosition().GetDistance(entry.playerPosition) > 128.0F) return std::nullopt;
			return EntryContext{ std::move(reference), player, std::move(node) };
		}

		void ReplayAutomatic(RE::ObjectRefHandle door, RE::NiAVObject* node, std::uint64_t game,
			std::uint64_t cancellation, std::int32_t request)
		{
			if (game != epoch.load() || cancellation != entryCancellation.load()) return;
			replay = ReplayIdentity{ door, game, cancellation, request };
			struct ReplayScope { ~ReplayScope() { replay.reset(); } } replayScope;
			if (game == epoch.load() && cancellation == entryCancellation.load()) automaticCallback(node, 1, true);
			if (replay) logger::info("Automatic entry request {} was refused by the engine during replay", request);
		}

		void Resume(const PendingEntry& entry)
		{
			auto context = ContextOf(entry);
			if (!context) {
				logger::info("Discarded entry request {} after its source, player or destination changed", entry.request);
				return;
			}
			auto reference = context->reference.get();
			if (std::holds_alternative<AutomaticEntry>(entry.continuation)) {
				ReplayAutomatic(entry.trigger, context->node.get(), entry.game, entry.cancellation, entry.request);
				return;
			}
			logger::info("Resuming player entry request {} on {:08X}", entry.request, reference->GetFormID());
			const auto& pick = std::get<PickEntry>(entry.continuation);
			if (entry.cancellation == entryCancellation.load()) originalActivate(reference, context->player, pick.argument, pick.object, pick.count, pick.defaultOnly);
		}

		bool CompleteEntryConfirmation(RE::StaticFunctionTag*, std::int32_t request, bool enter)
		{
			std::scoped_lock lock(pendingLock);
			if (!pending || pending->request != request || pending->game != epoch.load() ||
				pending->phase == EntryPhase::Accepted || pending->phase == EntryPhase::Resuming) return false;
			if (enter) {
				pending->phase = EntryPhase::Accepted;
				pending->started = Clock::now();
			}
			else pending.reset();
			logger::info("Entry request {} completed: enter={}", request, enter);
			return true;
		}

		void ContinueEntryConfirmation(RE::StaticFunctionTag*, std::int32_t request)
		{
			const auto game = epoch.load();
			{
				std::scoped_lock lock(pendingLock);
				if (!pending || pending->request != request || pending->game != game ||
					pending->phase != EntryPhase::Accepted) return;
				pending->phase = EntryPhase::Resuming;
				pending->started = Clock::now();
			}
		}

		bool IsEntryRequestPending(RE::StaticFunctionTag*, std::int32_t request)
		{
			std::scoped_lock lock(pendingLock);
			return pending && pending->request == request && pending->game == epoch.load() &&
				(pending->phase == EntryPhase::Confirming || pending->phase == EntryPhase::PromptClaimed);
		}

		bool ClaimEntryPrompt(RE::StaticFunctionTag*, std::int32_t request)
		{
			std::scoped_lock lock(pendingLock);
			if (!pending || pending->request != request || pending->game != epoch.load() ||
				pending->phase != EntryPhase::Confirming) return false;
			pending->phase = EntryPhase::PromptClaimed;
			pending->started = Clock::now();
			return true;
		}

		void AllowEntry(std::int32_t request, const char* reason)
		{
			std::scoped_lock lock(pendingLock);
			if (!pending || pending->request != request || pending->game != epoch.load() ||
				(pending->phase != EntryPhase::Querying && pending->phase != EntryPhase::Confirming)) return;
			pending->phase = EntryPhase::Resuming;
			pending->started = Clock::now();
			logger::warn("Entry request {} {}; allowing entry", request, reason);
		}

		bool PromptShowing(const PendingEntry& entry)
		{
			auto ui = RE::UI::GetSingleton();
			return entry.phase == EntryPhase::PromptClaimed && ui && ui->IsMenuOpen(RE::MessageBoxMenu::MENU_NAME);
		}

		bool Stale(PendingEntry& entry)
		{
			const auto now = Clock::now();
			if (PromptShowing(entry)) {
				entry.started = now;
				return false;
			}
			if (auto ui = RE::UI::GetSingleton(); ui && ui->GameIsPaused()) {
				entry.started = now;
				return false;
			}
			return now - entry.started >= kEntryTimeout;
		}

		void ExpireRequest(std::int32_t request)
		{
			EntryPhase phase{};
			{
				std::scoped_lock lock(pendingLock);
				if (!pending || pending->request != request) return;
				if (!Stale(*pending)) return;
				phase = pending->phase;
				if (phase == EntryPhase::Accepted || phase == EntryPhase::Resuming || phase == EntryPhase::PromptClaimed) {
					logger::warn("Entry request {} did not finish its confirmation; cleared", request);
					pending.reset();
					return;
				}
			}
			AllowEntry(request, phase == EntryPhase::Querying ? "timed out waiting for the entry policy" : "timed out before its warning appeared");
		}

		class DomainResult final : public RE::BSScript::IStackCallbackFunctor
		{
		public:
			DomainResult(std::uint64_t game, std::int32_t request) : game(game), request(request) {}
			DomainResult(std::uint64_t game, RE::FormID reference, std::uint64_t query) : game(game), reference(reference), query(query) {}
			void operator()(RE::BSScript::Variable value) override
			{
				const auto domain = value.IsInt() ? value.GetSInt() : -1;
				const bool valid = value.IsInt();
				mainTasks.Push([game = game, request = request, reference = reference, query = query, domain, valid] {
					if (game != epoch) return;
					if (request) {
						std::optional<PendingEntry> entry;
						{
							std::scoped_lock lock(pendingLock);
							if (!pending || pending->request != request || pending->phase != EntryPhase::Querying) return;
							entry = pending;
						}
						if (std::holds_alternative<AutomaticEntry>(entry->continuation) && !ContextOf(*entry)) {
							std::scoped_lock lock(pendingLock);
							if (pending && pending->request == request && pending->game == game) pending.reset();
							return;
						}
						if (!valid) {
							AllowEntry(request, "received no integer from the entry policy");
						} else if (domain < 0) {
							if (CompleteEntryConfirmation(nullptr, request, true)) ContinueEntryConfirmation(nullptr, request);
						} else {
							{
								std::scoped_lock lock(pendingLock);
								if (!pending || pending->request != request) return;
								pending->phase = EntryPhase::Confirming;
								pending->started = Clock::now();
							}
							auto vm = RE::BSScript::Internal::VirtualMachine::GetSingleton();
							auto controller = Controller();
							auto trigger = entry->trigger.get();
							RE::BSTSmartPointer<RE::BSScript::IStackCallbackFunctor> result;
							if (!vm || !controller || !trigger) {
								AllowEntry(request, "could not dispatch its confirmation");
								return;
							}
							std::unique_ptr<RE::BSScript::IFunctionArguments> arguments{
								RE::MakeFunctionArguments(trigger.get(), std::int32_t(domain), std::int32_t(request)) };
							if (!vm->DispatchMethodCall(controller, "RequestEntryConfirmation", arguments.get(), result)) {
								AllowEntry(request, "could not dispatch its confirmation");
							}
						}
					} else {
						auto found = visuals.find(reference);
						if (found == visuals.end() || found->second.query != query) return;
						auto& visual = found->second;
						visual.query = 0;
						auto ref = visual.reference.get();
						if (!valid || domain < 0 || !ref || !ref->Is3DLoaded() || ref->IsDisabled() || ref->IsDeleted()) {
							Stop(visual);
							return;
						}
						auto shader = RE::TESForm::LookupByID<RE::TESEffectShader>(ShaderFor(ref.get()));
						if (visual.effect && (visual.effect->finished || visual.effect->effectData != shader)) Stop(visual);
						if (!visual.effect && shader) {
							auto controller = std::make_unique<EntryShaderController>(ref->CreateRefHandle(), shader);
							RE::BSSimpleList<RE::ReferenceEffect*> effects;
							static_assert(sizeof(effects) == 0x10);
							// CommonLib declares ReferenceEffect**, but AE 34761 writes a list head.
							controller->Start(reinterpret_cast<RE::ReferenceEffect**>(&effects));
							auto effect = effects.empty() ? nullptr : effects.front();
							if (effect) {
								effect->ownController = true;
								effect->lifetime = -1.0F;
								controller.release();
								visual.effect.reset(effect->As<RE::ShaderReferenceEffect>());
							}
							if (visual.effect) logger::info("Entry fog: reference={:08X}, domain={}, shader={:08X}",
								reference, domain, shader->GetFormID());
							else logger::warn("Entry shader could not attach: reference={:08X}, shader={:08X}",
								reference, shader->GetFormID());
						}
					}
				});
			}
			void SetObject(const ScriptObject&) override {}
		private:
			std::uint64_t game;
			std::int32_t request{};
			RE::FormID reference{};
			std::uint64_t query{};
		};

		bool Query(const Destination& destination, RE::BSTSmartPointer<RE::BSScript::IStackCallbackFunctor> result)
		{
			auto vm = RE::BSScript::Internal::VirtualMachine::GetSingleton();
			auto controller = Controller();
			if (!vm || !controller) return false;
			std::unique_ptr<RE::BSScript::IFunctionArguments> arguments{
				RE::MakeFunctionArguments(destination.reference.get()) };
			return vm->DispatchMethodCall(controller,
				destination.prospective ? "ScriptedEntryWarningDomain" : "EntryWarningDomain", arguments.get(), result);
		}

		bool BeginEntry(RE::TESObjectREFR* reference, const Destination& destination, std::variant<PickEntry, AutomaticEntry> continuation,
			std::uint64_t game, std::uint64_t cancellation)
		{
			auto player = RE::PlayerCharacter::GetSingleton();
			std::int32_t request;
			{
				std::scoped_lock lock(pendingLock);
				if (game != epoch.load() || cancellation != entryCancellation.load()) return true;
				if (pending && !Stale(*pending)) {
					logger::info("Entry attempt on {:08X} declined while request {} is pending", reference->GetFormID(), pending->request);
					return true;
				}
				if (pending) logger::warn("Dropped stalled entry request {}", pending->request);
				if (requestSequence == 0x7FFFFFFF) {
					logger::error("Entry request identity exhausted; entry allowed without a warning");
					pending.reset();
					return false;
				}
				request = static_cast<std::int32_t>(++requestSequence);
				pending = PendingEntry{ reference->CreateRefHandle(), player->GetParentCell()->GetFormID(), player->GetPosition(),
					std::move(continuation), request, game, cancellation };
			}
			try {
				logger::info("Entry request {} queued on {:08X}", request, reference->GetFormID());
				RE::BSTSmartPointer<RE::BSScript::IStackCallbackFunctor> result{ new DomainResult(game, request) };
				if (Query(destination, result)) return true;
				logger::warn("Cannot query entry policy for {:08X}; allowing entry", reference->GetFormID());
			} catch (...) {
				logger::error("Entry request {} policy dispatch failed; allowing entry", request);
			}
			std::scoped_lock lock(pendingLock);
			if (pending && pending->request == request && pending->game == game) pending.reset();
			return false;
		}

		bool GuardActivation(RE::TESObjectREFR* reference, RE::TESObjectREFR* activator, std::uint8_t argument,
			RE::TESBoundObject* object, std::int32_t count, bool defaultOnly)
		{
			auto player = RE::PlayerCharacter::GetSingleton();
			auto destination = Resolve(reference);
			if (activator == player && player && player->GetParentCell() && destination.reference && MayEnterDomain(destination) &&
				BeginEntry(reference, destination, PickEntry{ object, count, argument, defaultOnly }, epoch.load(), entryCancellation.load())) return true;
			return originalActivate(reference, activator, argument, object, count, defaultOnly);
		}

		bool GuardAutomaticTravel(RE::TESObjectREFR* door) noexcept
		{
			try {
				const auto cancellation = entryCancellation.load();
				if (replay) {
					if (replay->game != epoch.load() || replay->cancellation != cancellation) {
						replay.reset();
						return true;
					}
					if (replay->door != door->CreateRefHandle()) return true;
					logger::info("Replaying automatic entry request {} once on {:08X}", replay->request, door->GetFormID());
					replay.reset();
					return false;
				}
				AutomaticDoor target;
				{
					std::scoped_lock lock(automaticLock);
					auto found = automaticDoors.find(door->GetFormID());
					if (found == automaticDoors.end() || found->second.game != epoch.load()) return false;
					target = found->second;
				}
				const auto callbackThread = GetCurrentThreadId();
				mainTasks.Push([target, cancellation, callbackThread] {
					if (target.game != epoch.load() || cancellation != entryCancellation.load()) return;
					auto reference = target.door.get();
					auto player = RE::PlayerCharacter::GetSingleton();
					if (!reference || !player || !player->GetParentCell() || player->IsDead() ||
						reference->IsDisabled() || reference->IsDeleted()) return;
					auto node = RE::NiPointer<RE::NiAVObject>{ reference->Get3D() };
					const auto world = player->GetWorldspace();
					if (!node || world != reference->GetWorldspace() ||
						(!world && player->GetParentCell() != reference->GetParentCell()) ||
						player->GetPosition().GetDistance(node->world.translate) > 384.0F) return;
					auto teleport = TeleportDestination(reference.get());
					auto destination = Resolve(reference.get());
					if (!teleport.reference) return;
					if (!destination.reference || !MayEnterDomain(destination)) {
						ReplayAutomatic(target.door, node.get(), target.game, cancellation, 0);
						return;
					}
					logger::info("Automatic entry attempt on {:08X}: callbackThread={}, main={}", reference->GetFormID(), callbackThread, GetCurrentThreadId());
					if (!BeginEntry(reference.get(), destination,
						AutomaticEntry{ world ? world->GetFormID() : 0, teleport.reference->CreateRefHandle() }, target.game, cancellation)) {
						ReplayAutomatic(target.door, node.get(), target.game, cancellation, 0);
					}
				});
				return true;
			} catch (...) {
				logger::error("Automatic entry queue failed; preserving original travel");
				return false;
			}
		}

		void Update() noexcept
		{
			try {
				mainThread.store(GetCurrentThreadId());
				mainTasks.Drain([](auto& task) {
					try { task(); }
					catch (...) { logger::error("Entry main-thread task failed"); }
				});
				std::int32_t request{};
				std::optional<PendingEntry> entry;
				{
					std::scoped_lock lock(pendingLock);
					auto ui = RE::UI::GetSingleton();
					const bool paused = ui && ui->GameIsPaused();
					if (pending && !paused && (pending->phase == EntryPhase::Querying || pending->phase == EntryPhase::Confirming) &&
						std::holds_alternative<AutomaticEntry>(pending->continuation) && !ContextOf(*pending)) {
						logger::info("Discarded automatic entry request {} before its prompt after source context changed", pending->request);
						pending.reset();
					}
					if (pending) {
						request = pending->request;
						if (pending->phase == EntryPhase::Resuming && !paused) entry = pending;
					}
				}
				if (entry) {
					try { Resume(*entry); }
					catch (...) { logger::error("Entry request {} continuation failed", entry->request); }
					std::scoped_lock lock(pendingLock);
					if (pending && pending->request == entry->request && pending->game == entry->game) pending.reset();
				} else if (request) ExpireRequest(request);
			} catch (...) {
				logger::error("Entry main-thread update failed");
			}
		}

		void InstallAutomaticTravel()
		{
			if (!REL::Module::IsAE()) return;
			// es-audit: ae-only 17933+0x11F calls 19846
			const auto callbackID = REL::ID(17933).id();
			const auto handleID = REL::ID(19846).id();
			std::uintptr_t callback{}, handle{};
			for (const auto& mapping : REL::Offset2ID{}) {
				if (mapping.id == callbackID) callback = REL::Module::get().base() + mapping.offset;
				if (mapping.id == handleID) handle = REL::Module::get().base() + mapping.offset;
			}
			if (!callback || !handle) {
				logger::error("Automatic entry hook disabled: Address Library mapping missing");
				return;
			}
			const auto patch = callback + 0x117;
			constexpr std::array<std::uint8_t, 18> boundary{
				0x40, 0x84, 0xF6, 0x74, 0x66, 0x83, 0xFD, 0x01, 0x75, 0x61,
				0x48, 0x8D, 0x54, 0x24, 0x68, 0x48, 0x8B, 0xCB };
			constexpr std::array<std::uint8_t, 16> continuation{
				0x48, 0x8B, 0xCB, 0xE8, 0x20, 0xBA, 0x07, 0x00, 0x48, 0x8B, 0xF0, 0x48, 0x8D, 0x4C, 0x24, 0x20 };
			std::int32_t displacement;
			std::memcpy(&displacement, reinterpret_cast<const void*>(patch + 9), sizeof(displacement));
			if (std::memcmp(reinterpret_cast<const void*>(patch - 10), boundary.data(), boundary.size()) ||
				std::memcmp(reinterpret_cast<const void*>(callback + 0x178), continuation.data(), continuation.size()) ||
				*reinterpret_cast<const std::uint8_t*>(patch + 8) != 0xE8 || patch + 13 + displacement != handle) {
				logger::error("Automatic entry hook disabled: travel boundary signature mismatch");
				return;
			}
			class Stub : public Xbyak::CodeGenerator
			{
			public:
				explicit Stub(std::uintptr_t callback)
				{
					Xbyak::Label skip;
					pushfq(); push(rax); push(rcx); push(rdx); push(r8); push(r9); push(r10); push(r11); push(rbx);
					mov(rbx, rsp); sub(rsp, 0x80); and_(rsp, static_cast<std::uint32_t>(-16));
					for (int i = 0; i < 6; ++i) movdqu(ptr[rsp + 0x20 + 16 * i], Xbyak::Xmm(i));
					mov(rcx, ptr[rbx]); mov(rax, reinterpret_cast<std::uintptr_t>(GuardAutomaticTravel)); call(rax);
					test(al, al); jnz(skip, T_NEAR);
					Restore();
					lea(rdx, ptr[rsp + 0x68]); mov(rcx, rbx);
					jmp(ptr[rip]); dq(callback + 0x11F);
					L(skip);
					Restore();
					jmp(ptr[rip]); dq(callback + 0x178);
					ready();
				}
			private:
				void Restore()
				{
					for (int i = 0; i < 6; ++i) movdqu(Xbyak::Xmm(i), ptr[rsp + 0x20 + 16 * i]);
					mov(rsp, rbx); pop(rbx); pop(r11); pop(r10); pop(r9); pop(r8); pop(rdx); pop(rcx); pop(rax); popfq();
				}
			} stub(callback);
			auto& trampoline = SKSE::GetTrampoline();
			const auto code = reinterpret_cast<std::uintptr_t>(trampoline.allocate(stub.getSize()));
			std::memcpy(reinterpret_cast<void*>(code), stub.getCode(), stub.getSize());
			automaticCallback = reinterpret_cast<DistanceCallback*>(callback);
			trampoline.write_branch<5>(patch, code);
			REL::safe_fill(patch + 5, 0x90, 3);
			logger::info("Automatic entry travel hook installed");
		}

		void RefreshVisual(RE::FormID id, EntryVisual& visual)
		{
			if (visual.query) return;
			auto ref = visual.reference.get();
			auto destination = Resolve(ref.get(), false);
			if (!ref || !ref->Is3DLoaded() || ref->IsDisabled() || ref->IsDeleted() || !destination.reference || !MayEnterDomain(destination)) {
				Stop(visual);
				return;
			}
			visual.query = ++querySequence;
			RE::BSTSmartPointer<RE::BSScript::IStackCallbackFunctor> result{ new DomainResult(epoch, id, visual.query) };
			if (!Query(destination, result)) {
				visual.query = 0;
				Stop(visual);
			}
		}

		void RefreshEntryWarnings(RE::StaticFunctionTag*)
		{
			const auto game = epoch.load();
			mainTasks.Push([game] {
				if (game != epoch.load()) return;
				for (auto& [id, visual] : visuals) {
					visual.query = 0;
					RefreshVisual(id, visual);
				}
			});
		}

		void SetEntryShaderCandidate(RE::StaticFunctionTag*, std::int32_t candidate)
		{
			if (candidate < -1 || candidate >= static_cast<std::int32_t>(shaders.size())) return;
			mainTasks.Push([candidate] {
				shaderCandidate = candidate;
				for (auto& [id, visual] : visuals) {
					visual.query = 0;
					RefreshVisual(id, visual);
				}
			});
		}

		class AttachSink final : public RE::BSTEventSink<RE::TESCellAttachDetachEvent>
		{
			RE::BSEventNotifyControl ProcessEvent(const RE::TESCellAttachDetachEvent* event, RE::BSTEventSource<RE::TESCellAttachDetachEvent>*) override
			{
				if (!event || !event->reference) return RE::BSEventNotifyControl::kContinue;
				auto handle = event->reference->CreateRefHandle();
				const auto id = event->reference->GetFormID();
				const auto attached = event->attached;
				const auto game = epoch.load();
				const bool inlineCache = GetCurrentThreadId() == mainThread.load();
				if (inlineCache) {
					if (attached) {
						if (Candidate(event->reference.get())) TrackAutomaticDoor(event->reference.get());
					} else {
						std::scoped_lock lock(automaticLock);
						automaticDoors.erase(id);
					}
				}
				mainTasks.Push([handle, id, attached, game, inlineCache] {
					if (game != epoch.load()) return;
					if (!attached) {
						if (!inlineCache) {
							std::scoped_lock lock(automaticLock);
							automaticDoors.erase(id);
						}
						if (auto found = visuals.find(id); found != visuals.end()) {
							Stop(found->second);
							visuals.erase(found);
						}
					} else if (auto ref = handle.get(); ref && Candidate(ref.get())) {
						if (!inlineCache) TrackAutomaticDoor(ref.get());
						auto [found, inserted] = visuals.try_emplace(id, EntryVisual{ handle });
						if (!inserted) {
							Stop(found->second);
							found->second = EntryVisual{ handle };
						}
						RefreshVisual(id, found->second);
					}
				});
				return RE::BSEventNotifyControl::kContinue;
			}
		} attachSink;

		bool StageDone(const RE::TESQuest* quest, std::uint16_t stage)
		{
			// GetStage returns the highest completed stage. The executed-stage list walk does not
			// report every stage Papyrus GetStageDone does (measured: list 5,0 while 5, 10, 15, 20 were done).
			if (!quest || stage == 0) return false;
			if (quest->currentStage == stage) return true;
			if (!quest->executedStages) return false;
			for (const auto& row : *quest->executedStages) {
				if (row.data.index == stage) return true;
			}
			return false;
		}

		bool IsStartBlocked(RE::StaticFunctionTag*)
		{
			auto data = RE::TESDataHandler::GetSingleton();
			if (!data) return true;
			if (startGates.empty()) {
				auto quest = data->LookupForm<RE::TESQuest>(0x3372B, "Skyrim.esm");
				return !quest || !quest->IsCompleted();
			}
			for (const auto& gate : startGates) {
				auto quest = data->LookupForm<RE::TESQuest>(gate.quest.local, gate.quest.plugin.c_str());
				bool stageMatched = gate.startStages.empty();
				if (!stageMatched && quest) {
					for (const auto stage : gate.startStages) {
						if (StageDone(quest, static_cast<std::uint16_t>(stage))) {
							stageMatched = true;
							break;
						}
					}
				}
				RE::TESQuest* end = nullptr;
				if (gate.endUntilCompleted && !gate.endQuest.plugin.empty()) {
					end = data->LookupForm<RE::TESQuest>(gate.endQuest.local, gate.endQuest.plugin.c_str());
				}
				if (StartGate::Active(gate.untilCompleted, quest == nullptr, quest && quest->IsCompleted(),
						!gate.startStages.empty(), stageMatched, gate.endUntilCompleted, end == nullptr, end && end->IsCompleted())) {
					return true;
				}
			}
			return false;
		}
	}

	bool Install(std::uintptr_t pickAddress, std::uintptr_t activateAddress)
	{
		if (!pickAddress || !activateAddress) return false;
		const auto call = pickAddress + 0x10D;
		std::int32_t displacement;
		std::memcpy(&displacement, reinterpret_cast<const void*>(call + 1), sizeof(displacement));
		if (*reinterpret_cast<const std::uint8_t*>(call) != 0xE8 || call + 5 + displacement != activateAddress) {
			const auto bytes = reinterpret_cast<const std::uint8_t*>(call);
			logger::error("Entry activation hook disabled: expected E8 call to {:X}; found {:02X} {:02X} {:02X} {:02X} {:02X}, target {:X}",
				activateAddress, bytes[0], bytes[1], bytes[2], bytes[3], bytes[4], call + 5 + displacement);
			return false;
		}
		try {
			originalActivate = reinterpret_cast<Activate*>(activateAddress);
			if (!ES::InstallMainUpdate(Update)) return false;
			SKSE::GetTrampoline().write_call<5>(call, GuardActivation);
			try {
				InstallAutomaticTravel();
			} catch (const std::exception& error) {
				logger::error("Automatic entry hook installation failed: {}", error.what());
			}
			return true;
		} catch (const std::exception& error) {
			const auto bytes = reinterpret_cast<const std::uint8_t*>(call);
			logger::error("Entry activation hook installation failed: {}; expected E8 call to {:X}; found {:02X} {:02X} {:02X} {:02X} {:02X}",
				error.what(), activateAddress, bytes[0], bytes[1], bytes[2], bytes[3], bytes[4]);
			return false;
		}
	}

		bool QuestRunning(const RE::TESQuest* quest)
		{
			return quest && PapyrusQuestRunning(quest->data.flags.underlying(), quest->promoteTask != nullptr);
		}

		bool AnyStage(const RE::TESQuest* quest, const std::vector<std::uint16_t>& stages)
		{
			if (!quest) return false;
			for (const auto stage : stages) if (StageDone(quest, stage)) return true;
			return false;
		}

		struct BoundWindow
		{
			RE::TESQuest* quest{};
			bool requireRunning{};
			std::vector<std::uint16_t> startStages;
			RE::TESQuest* endQuest{};
			std::vector<std::uint16_t> ends;
			RE::TESObjectREFR* door{};
			bool hasDoor{};
			bool residenceRelease{};
		};
		struct BoundDomain
		{
			std::string key;
			PolicyEval::Class classification{ PolicyEval::Class::Locked };
			bool questOwned{};
			RE::TESQuest* ownerQuest{};
			std::int32_t ownerAlias{ -1 };
			bool allowAfterRelease{};
			std::vector<BoundWindow> windows;
		};
		struct BoundOwner
		{
			std::string key;
			RE::TESQuest* quest{};
			std::int32_t alias{ -1 };
			bool suspended{};
		};
		std::vector<BoundDomain> policies;
		std::vector<BoundOwner> owners;
		std::unordered_set<RE::FormID> unsafeCells;
		std::unordered_set<RE::FormID> ignoredKills;
		std::unordered_set<RE::FormID> dungeonKeywords;

		PolicyEval::Class ClassOf(PackLoader::Classification value)
		{
			if (value == PackLoader::Classification::Returnable) return PolicyEval::Class::Returnable;
			if (value == PackLoader::Classification::Conditional) return PolicyEval::Class::Conditional;
			return PolicyEval::Class::Locked;
		}

		const BoundDomain* PolicyOf(std::int32_t domain)
		{
			if (domain < 0 || static_cast<std::size_t>(domain) >= policies.size() || policies[domain].key.empty()) return nullptr;
			return &policies[domain];
		}

		PolicyEval::Window AsWindow(const BoundWindow& window)
		{
			PolicyEval::Window out;
			out.requireRunning = window.requireRunning;
			out.running = QuestRunning(window.quest);
			out.stageMatched = window.startStages.empty() || AnyStage(window.quest, window.startStages);
			out.hasEnds = !window.ends.empty();
			out.endMatched = AnyStage(window.endQuest, window.ends);
			out.hasDoor = window.hasDoor;
			out.doorLocked = window.door && window.door->IsLocked();
			out.residenceRelease = window.residenceRelease;
			return out;
		}

		std::vector<PolicyEval::Window> WindowsOf(const BoundDomain& policy)
		{
			std::vector<PolicyEval::Window> windows;
			windows.reserve(policy.windows.size());
			for (const auto& window : policy.windows) windows.push_back(AsWindow(window));
			return windows;
		}

		bool PolicyDomainBlocked(RE::StaticFunctionTag*, std::int32_t domain)
		{
			const auto* policy = PolicyOf(domain);
			return policy && PolicyEval::Blocked(policy->classification, WindowsOf(*policy));
		}

		bool PolicyReleased(RE::StaticFunctionTag*, std::int32_t domain)
		{
			const auto* policy = PolicyOf(domain);
			if (!policy) return false;
			bool anyEnd = false;
			for (const auto& window : policy->windows) if (AnyStage(window.endQuest, window.ends)) anyEnd = true;
			return PolicyEval::Released(policy->allowAfterRelease, anyEnd, policy->classification, WindowsOf(*policy));
		}

		bool PolicyQuestRecovery(RE::StaticFunctionTag*, std::int32_t domain)
		{
			const auto* policy = PolicyOf(domain);
			return policy && policy->questOwned;
		}

		bool PolicyAliasOwns(RE::StaticFunctionTag*, RE::TESQuest* quest, std::int32_t aliasId)
		{
			auto player = RE::PlayerCharacter::GetSingleton();
			if (!QuestRunning(quest) || !player || aliasId < 0) return false;
			for (auto alias : quest->aliases) {
				if (!alias || static_cast<std::int32_t>(alias->aliasID) != aliasId || alias->QType() != "Ref") continue;
				auto ref = static_cast<RE::BGSRefAlias*>(alias)->GetReference();
				return ref && ref->GetFormID() == player->GetFormID();
			}
			return false;
		}

		bool PolicyStageDone(RE::StaticFunctionTag*, RE::TESQuest* quest, std::int32_t stage)
		{
			return stage > 0 && stage <= 0xFFFF && StageDone(quest, static_cast<std::uint16_t>(stage));
		}

		bool PolicyQuestRunning(RE::StaticFunctionTag*, RE::TESQuest* quest)
		{
			return QuestRunning(quest);
		}

		std::string PolicyDomainKey(RE::StaticFunctionTag*, std::int32_t domain)
		{
			const auto* policy = PolicyOf(domain);
			return policy ? policy->key : "";
		}

		std::int32_t PolicyDomainCount(RE::StaticFunctionTag*)
		{
			std::int32_t count = 0;
			for (const auto& policy : policies) if (!policy.key.empty()) ++count;
			return count;
		}

		bool IsUnsafeCell(RE::StaticFunctionTag*, RE::TESObjectCELL* cell)
		{
			return cell && unsafeCells.contains(cell->GetFormID());
		}

		bool IsDungeonLocation(RE::StaticFunctionTag*, RE::BGSLocation* location)
		{
			if (!location) return false;
			for (const auto id : dungeonKeywords) if (location->HasKeywordID(id)) return true;
			return false;
		}

		bool IsIgnoredKillTarget(RE::StaticFunctionTag*, RE::Actor* actor)
		{
			if (!actor) return false;
			if (ignoredKills.contains(actor->GetFormID())) return true;
			if (auto* base = actor->GetBaseObject(); base && ignoredKills.contains(base->GetFormID())) return true;
			if (auto* npc = actor->GetActorBase(); npc && ignoredKills.contains(npc->GetFormID())) return true;
			return false;
		}

	void DataLoaded(bool warningsAvailable)
	{
		auto data = RE::TESDataHandler::GetSingleton();
		LoadShaderSettings();
		const auto directory = std::filesystem::path(REL::Module::get().filePath()).parent_path() / "Data" / "SKSE" / "Plugins" / "ElderSoulsDeath";
		const auto loaded = PackLoader::Load(directory, [&](const std::string& plugin) {
			return data && data->LookupLoadedModByName(plugin) != nullptr;
		});
		for (const auto& notice : loaded.notices) {
			if (notice.error) logger::error("{}", notice.text);
			else logger::info("{}", notice.text);
		}
		StageConfirms::DataLoaded(loaded.stageConfirms);
		for (const auto& binding : loaded.gates) {
			auto trigger = data->LookupForm(binding.trigger.local, binding.trigger.plugin.c_str());
			auto destination = data->LookupForm<RE::TESObjectREFR>(binding.destination.local, binding.destination.plugin.c_str());
			auto quest = binding.quest.plugin.empty() ? nullptr :
				data->LookupForm<RE::TESQuest>(binding.quest.local, binding.quest.plugin.c_str());
			if (trigger && destination && (binding.quest.plugin.empty() || quest)) gates[trigger->GetFormID()] = {
				destination->CreateRefHandle(), binding.prospective, quest, binding.firstStage, binding.endStage, binding.intercept,
				static_cast<ShaderKind>(binding.shader) };
			else logger::warn("Entry binding skipped: trigger {}:{:06X}, destination {}:{:06X}, quest {}:{:06X}",
				binding.trigger.plugin, binding.trigger.local, binding.destination.plugin, binding.destination.local,
				binding.quest.plugin.empty() ? "(none)" : binding.quest.plugin, binding.quest.local);
		}
		for (const auto& entry : loaded.forms) {
			if (auto form = data->LookupForm(entry.form.local, entry.form.plugin.c_str())) domainIndex.Add(entry.domain, form->GetFormID());
			else logger::error("Realm domain {} form {}:{:06X} is not loaded",
				entry.domain >= 0 && static_cast<std::size_t>(entry.domain) < loaded.keys.size() ? loaded.keys[static_cast<std::size_t>(entry.domain)] : "",
				entry.form.plugin, entry.form.local);
		}
		for (const auto& spec : loaded.allowlist) {
			if (auto form = data->LookupForm(spec.local, spec.plugin.c_str())) flagAllowlist.insert(form->GetFormID());
		}
		if (warningsAvailable) RE::ScriptEventSourceHolder::GetSingleton()->AddEventSink<RE::TESCellAttachDetachEvent>(&attachSink);
		logger::info("Guarded entry bindings loaded: {}; realm domain forms: {}; flag allow-list worlds: {}",
			gates.size(), domainIndex.Size(), flagAllowlist.size());
		startGates = loaded.startGates;
		for (const auto& gate : startGates) {
			if (!data->LookupForm<RE::TESQuest>(gate.quest.local, gate.quest.plugin.c_str())) {
				logger::error("Start gate quest {}:{:06X} is not loaded", gate.quest.plugin, gate.quest.local);
			}
		}
		if (startGates.empty()) logger::info("No start pack: initialization waits until MQ101 completes");
		else logger::info("Start gates loaded: {}", startGates.size());
		SkillSettings::Apply();
		policies.assign(loaded.policies.size(), {});
		for (const auto& row : loaded.policies) {
			if (row.key.empty() || row.index < 0) continue;
			auto& policy = policies[static_cast<std::size_t>(row.index)];
			policy.key = row.key;
			policy.classification = ClassOf(row.classification);
			policy.questOwned = row.questOwned;
			policy.ownerQuest = row.ownerQuest.plugin.empty() ? nullptr :
				data->LookupForm<RE::TESQuest>(row.ownerQuest.local, row.ownerQuest.plugin.c_str());
			policy.ownerAlias = row.ownerAlias;
			policy.allowAfterRelease = row.allowAfterRelease;
			for (const auto& window : row.windows) {
				BoundWindow bound;
				bound.requireRunning = window.requireRunning;
				bound.residenceRelease = window.residenceRelease;
				bound.hasDoor = !window.door.plugin.empty();
				if (!window.quest.plugin.empty()) bound.quest = data->LookupForm<RE::TESQuest>(window.quest.local, window.quest.plugin.c_str());
				if (!window.endQuest.plugin.empty()) bound.endQuest = data->LookupForm<RE::TESQuest>(window.endQuest.local, window.endQuest.plugin.c_str());
				if (bound.hasDoor) bound.door = data->LookupForm<RE::TESObjectREFR>(window.door.local, window.door.plugin.c_str());
				for (const auto stage : window.startStages) bound.startStages.push_back(static_cast<std::uint16_t>(stage));
				for (const auto stage : window.ends) bound.ends.push_back(static_cast<std::uint16_t>(stage));
				policy.windows.push_back(std::move(bound));
			}
		}
		owners.assign(loaded.owners.size(), {});
		for (const auto& row : loaded.owners) {
			if (row.key.empty()) continue;
			auto& owner = owners[static_cast<std::size_t>(row.index)];
			owner.key = row.key;
			owner.alias = row.alias;
			owner.quest = data->LookupForm<RE::TESQuest>(row.quest.local, row.quest.plugin.c_str());
		}
		ignoredKills.clear();
		for (const auto& cell : loaded.unsafeCells) {
			if (auto form = data->LookupForm(cell.local, cell.plugin.c_str())) unsafeCells.insert(form->GetFormID());
		}
		for (const auto& form : loaded.ignoredTargets) {
			if (!data->LookupLoadedModByName(form.plugin.c_str())) continue;
			if (auto resolved = data->LookupForm(form.local, form.plugin.c_str())) ignoredKills.insert(resolved->GetFormID());
			else logger::warn("Ignored kill target {}:{:06X} is not loaded", form.plugin, form.local);
		}
		dungeonKeywords.clear();
		for (auto keyword : data->GetFormArray<RE::BGSKeyword>()) {
			if (!keyword) continue;
			const auto edid = keyword->GetFormEditorID();
			if (edid && IsDungeonEditorId(edid)) dungeonKeywords.insert(keyword->GetFormID());
		}
		logger::info("Realm policy loaded: {} domains, {} recovery owners, {} unsafe cells, {} dungeon keywords, {} ignored kill targets",
			policies.size(), owners.size(), unsafeCells.size(), dungeonKeywords.size(), ignoredKills.size());
	}

	void WorldLoaded()
	{
		logger::info("Death trampoline after hooks: {} / {} bytes", SKSE::GetTrampoline().allocated_size(), SKSE::GetTrampoline().capacity());
		const auto game = epoch.load();
		if (auto world = RE::TES::GetSingleton()) {
			world->ForEachReference([](RE::TESObjectREFR* reference) {
				if (reference && Candidate(reference)) {
					TrackAutomaticDoor(reference);
					if (reference->Is3DLoaded()) visuals.try_emplace(reference->GetFormID(), EntryVisual{ reference->CreateRefHandle() });
				}
				return RE::BSContainer::ForEachResult::kContinue;
			});
		}
		mainTasks.Push([game] {
			if (game != epoch.load()) return;
			for (auto& [id, visual] : visuals) RefreshVisual(id, visual);
		});
	}

	void CancelPending()
	{
		std::scoped_lock lock(pendingLock);
		++entryCancellation;
		pending.reset();
	}

	void Reset()
	{
		++epoch;
		CancelPending();
		replay.reset();
		mainTasks.Discard();
		{
			std::scoped_lock lock(automaticLock);
			automaticDoors.clear();
		}
		for (auto& [id, visual] : visuals) Stop(visual);
		visuals.clear();
	}

	void Save(SKSE::SerializationInterface* serial)
	{
		if (!serial->WriteRecord(0x45574152, 1, requestSequence)) logger::error("Cannot save entry request identity");
	}

	bool LoadRecord(SKSE::SerializationInterface* serial, std::uint32_t type, std::uint32_t version, std::uint32_t length)
	{
		if (type != 0x45574152) return false;
		std::uint32_t saved{};
		if (version == 1 && length == sizeof(saved) && serial->ReadRecordData(saved) == sizeof(saved)) {
			requestSequence = std::max(requestSequence, std::min(saved, 0x7FFFFFFFU));
		}
		return true;
	}

	void Register(RE::BSScript::IVirtualMachine* vm)
	{
		vm->RegisterFunction("CompleteEntryConfirmation", "ESDeathNative", CompleteEntryConfirmation);
		vm->RegisterFunction("ContinueEntryConfirmation", "ESDeathNative", ContinueEntryConfirmation);
		vm->RegisterFunction("IsEntryRequestPending", "ESDeathNative", IsEntryRequestPending);
		vm->RegisterFunction("ClaimEntryPrompt", "ESDeathNative", ClaimEntryPrompt);
		vm->RegisterFunction("RefreshEntryWarnings", "ESDeathNative", RefreshEntryWarnings);
		vm->RegisterFunction("SetEntryShaderCandidate", "ESDeathNative", SetEntryShaderCandidate);
		vm->RegisterFunction("DomainsAt", "ESDeathNative", DomainsAt);
		vm->RegisterFunction("IsWorldFastTravelBlocked", "ESDeathNative", IsWorldFastTravelBlocked, true);
		vm->RegisterFunction("FormAt", "ESDeathNative", FormAt, true);
		vm->RegisterFunction("IsStartBlocked", "ESDeathNative", IsStartBlocked, true);
		vm->RegisterFunction("PolicyDomainBlocked", "ESDeathNative", PolicyDomainBlocked);
		vm->RegisterFunction("PolicyReleased", "ESDeathNative", PolicyReleased);
		vm->RegisterFunction("PolicyQuestRecovery", "ESDeathNative", PolicyQuestRecovery);
		vm->RegisterFunction("PolicyAliasOwns", "ESDeathNative", PolicyAliasOwns);
		vm->RegisterFunction("PolicyStageDone", "ESDeathNative", PolicyStageDone);
		vm->RegisterFunction("PolicyQuestRunning", "ESDeathNative", PolicyQuestRunning);
		vm->RegisterFunction("PolicyDomainKey", "ESDeathNative", PolicyDomainKey);
		vm->RegisterFunction("PolicyDomainCount", "ESDeathNative", PolicyDomainCount);
		vm->RegisterFunction("IsUnsafeCell", "ESDeathNative", IsUnsafeCell, true);
		vm->RegisterFunction("IsDungeonLocation", "ESDeathNative", IsDungeonLocation, true);
		vm->RegisterFunction("IsIgnoredKillTarget", "ESDeathNative", IsIgnoredKillTarget, true);
	}
}
