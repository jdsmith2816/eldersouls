#include "StageConfirms.h"

#include <unordered_map>

namespace StageConfirms
{
	namespace
	{
		struct Key
		{
			std::uint32_t trigger{};
			std::uint32_t quest{};
			std::int32_t stage{};
			bool operator==(const Key& other) const
			{
				return trigger == other.trigger && quest == other.quest && stage == other.stage;
			}
		};

		struct KeyHash
		{
			std::size_t operator()(const Key& key) const
			{
				return (std::size_t(key.trigger) << 1) ^ std::size_t(key.quest) ^ std::size_t(key.stage);
			}
		};

		std::unordered_map<Key, std::uint32_t, KeyHash> rows;

	}

	void DataLoaded(const std::vector<PackLoader::StageConfirm>& specs)
	{
		rows.clear();
		auto* data = RE::TESDataHandler::GetSingleton();
		if (!data) return;
		for (const auto& spec : specs) {
			auto* quest = data->LookupForm<RE::TESQuest>(spec.quest.local, spec.quest.plugin.c_str());
			const auto destination = data->LookupFormID(spec.destination.local, spec.destination.plugin);
			const auto trigger = spec.trigger.plugin.empty() ? 0 :
				data->LookupFormID(spec.trigger.local, spec.trigger.plugin);
			if (quest && destination && (spec.trigger.plugin.empty() || trigger)) {
				rows[{ trigger, quest->GetFormID(), spec.stage }] = destination;
			} else {
				logger::warn("Stage confirm skipped: quest {}:{:06X}, stage {}", spec.quest.plugin, spec.quest.local, spec.stage);
			}
		}
		logger::info("Stage confirms loaded: {}", rows.size());
	}

	RE::TESObjectREFR* StageConfirmDestination(RE::StaticFunctionTag*, RE::TESObjectREFR* trigger, RE::TESQuest* quest, std::int32_t stage)
	{
		if (!quest) return nullptr;
		const Key exact{ trigger ? trigger->GetFormID() : 0, quest->GetFormID(), stage };
		auto found = rows.find(exact);
		if (found == rows.end()) found = rows.find({ 0, quest->GetFormID(), stage });
		if (found == rows.end()) return nullptr;
		return RE::TESForm::LookupByID<RE::TESObjectREFR>(found->second);
	}

	void Register(RE::BSScript::IVirtualMachine* vm)
	{
		vm->RegisterFunction("StageConfirmDestination", "ESDeathEntry", StageConfirmDestination);
	}
}
