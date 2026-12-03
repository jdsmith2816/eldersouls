#include "main.h"
#include "version.h"
#include <filesystem>

static INIDataVec spellsINI;
static INIDataVec perksINI;
static INIDataVec itemsINI;
static INIDataVec shoutsINI;
static INIDataVec levSpellsINI;
static INIDataVec packagesINI;
static INIDataVec outfitsINI;
static INIDataVec keywordsINI;
static INIDataVec deathItemsINI;

static FormDataVec<RE::SpellItem> spells;
static FormDataVec<RE::BGSPerk> perks;
static FormDataVec<RE::TESBoundObject> items;
static FormDataVec<RE::TESLevSpell> levSpells;
static FormDataVec<RE::TESShout> shouts;
static FormDataVec<RE::TESPackage> packages;
static FormDataVec<RE::BGSOutfit> outfits;
static FormDataVec<RE::BGSKeyword> keywords;
static FormDataVec<RE::TESLevItem> deathItems;

namespace
{
	bool HasApplicableKeyword(RE::TESNPC& a_actorbase, std::string_view a_editorID)
	{
		const auto matches = [a_editorID](const RE::BGSKeyword* a_keyword) {
			return a_keyword && iequals(a_keyword->formEditorID, a_editorID);
		};
		if (std::ranges::any_of(a_actorbase.GetKeywords(), matches)) {
			return true;
		}
		const auto race = a_actorbase.GetRace();
		return race && std::ranges::any_of(race->GetKeywords(), matches);
	}

	bool AddItem(RE::TESContainer& a_container, RE::TESBoundObject* a_item, ItemCount a_count)
	{
		bool added = false;
		const auto size = a_container.numContainerObjects;
		for (std::uint32_t i = 0; i < size; ++i) {
			if (const auto entry = a_container.containerObjects[i]; entry && entry->obj == a_item) {
				entry->count += a_count;
				added = true;
			}
		}
		if (!added) {
			const auto entries = RE::calloc<RE::ContainerObject*>(size + 1);
			for (std::uint32_t i = 0; i < size; ++i) {
				entries[i] = a_container.containerObjects[i];
			}
			entries[size] = new RE::ContainerObject(a_item, a_count);
			RE::free(a_container.containerObjects);
			a_container.containerObjects = entries;
			a_container.numContainerObjects = size + 1;
		}
		return true;
	}
}


namespace UTIL
{
	auto LookupFormType(const RE::FormType a_type) -> std::string
	{
		switch (a_type) {
		case RE::FormType::Faction:
			return "Faction";
		case RE::FormType::Class:
			return "Class";
		case RE::FormType::CombatStyle:
			return "CombatStyle";
		case RE::FormType::Race:
			return "Race";
		case RE::FormType::Outfit:
			return "Outfit";
		default:
			return std::string();
		}
	}


	bool FormIDToForm(const FormIDVec& a_formIDVec, FormVec& a_formVec, const std::string& a_type)
	{
		if (!a_formIDVec.empty()) {
			logger::info("			Starting {} lookup", a_type);
			for (auto filterID : a_formIDVec) {
				auto filterForm = RE::TESForm::LookupByID(filterID);
				if (filterForm) {
					auto formType = filterForm->GetFormType();
					auto const type = LookupFormType(formType);
					if (!type.empty()) {
						logger::info("				{} [0x{:08X}] SUCCESS", type, filterID);
						a_formVec.push_back(filterForm);
					} else {
						logger::error("				[0x{:08X}]) FAIL - wrong formtype ({})", filterID, formType);
						return false;
					}
				} else {
					logger::error("					[0x{:08X}] FAIL - form doesn't exist", filterID);
					return false;
				}
			}
		}
		return true;
	}


	auto GetNameMatch(const std::string& a_name, const StringVec& a_strings) -> bool
	{
		return std::any_of(a_strings.begin(), a_strings.end(), [&a_name](const std::string& str) {
			return iequals(str, a_name);
		});
	}


	auto GetFilterFormMatch(RE::TESNPC& a_actorbase, const FormVec& a_forms) -> bool
	{
		for (auto& form : a_forms) {
			if (form) {
				switch (form->GetFormType()) {
				case RE::FormType::CombatStyle:
					{
						const auto combatStyle = form->As<RE::TESCombatStyle>();
						if (combatStyle && a_actorbase.GetCombatStyle() == combatStyle) {
							return true;
						}
					}
					break;
				case RE::FormType::Class:
					{
						const auto npcClass = form->As<RE::TESClass>();
						if (npcClass && a_actorbase.IsInClass(npcClass)) {
							return true;
						}
					}
					break;
				case RE::FormType::Faction:
					{
						const auto faction = form->As<RE::TESFaction>();
						if (faction && std::ranges::any_of(a_actorbase.factions, [faction](const auto& entry) { return entry.faction == faction; })) {
							return true;
						}
					}
					break;
				case RE::FormType::Race:
					{
						const auto race = form->As<RE::TESRace>();
						if (race && a_actorbase.GetRace() == race) {
							return true;
						}
					}
					break;
				case RE::FormType::Outfit:
					{
						const auto outfit = form->As<RE::BGSOutfit>();
						if (outfit && a_actorbase.defaultOutfit == outfit) {
							return true;
						}
					}
					break;
				default:
					break;
				}
			}
		}
		return false;
	}


	auto GetKeywordsMatch(RE::TESNPC& a_actorbase, const StringVec& a_strings) -> bool
	{
		return std::any_of(a_strings.begin(), a_strings.end(), [&a_actorbase](const auto& str) {
			return HasApplicableKeyword(a_actorbase, str);
		});
	}
}


auto ReadINIs() -> bool
{
	logger::info("{:*^30}", "INI");

	std::vector<std::string> vec;
	const auto directory = std::filesystem::path(REL::Module::get().filePath()).parent_path() / "Data";
	for (const auto& entry : std::filesystem::directory_iterator(directory)) {
		if (entry.path().extension() == ".ini" && entry.path().string().find("_DISTR") != std::string::npos) {
			vec.push_back(entry.path().string());
		}
	}
	if (vec.empty()) {
		logger::warn("No .ini files with _DISTR suffix were found within the Data folder, aborting...");
		return false;
	}

	logger::info("{} matching inis found", vec.size());

	for (auto& path : vec) {
		logger::info("ini : {}", path);

		CSimpleIniA ini;
		ini.SetUnicode();
		ini.SetMultiKey();

		const auto rc = ini.LoadFile(path.c_str());
		if (rc < 0) {
			logger::error("	couldn't read path");
			continue;
		}

		GetDataFromINI(ini, "Spell", spellsINI);
		GetDataFromINI(ini, "Perk", perksINI);
		GetDataFromINI(ini, "Item", itemsINI);
		GetDataFromINI(ini, "Shout", shoutsINI);
		GetDataFromINI(ini, "LevSpell", levSpellsINI);
		GetDataFromINI(ini, "Package", packagesINI);
		GetDataFromINI(ini, "Outfit", outfitsINI);
		GetDataFromINI(ini, "Keyword", keywordsINI);
		GetDataFromINI(ini, "DeathItem", deathItemsINI);
	}

	return true;
}


auto LookupAllForms() -> bool
{
	if (const auto dataHandler = RE::TESDataHandler::GetSingleton(); dataHandler) {
		logger::info("{:*^30}", "LOOKUP");

		if (!spellsINI.empty()) {
			LookupForms("Spell", spellsINI, spells);
		}
		if (!perksINI.empty()) {
			LookupForms("Perk", perksINI, perks);
		}
		if (!itemsINI.empty()) {
			LookupForms("Item", itemsINI, items);
		}
		if (!shoutsINI.empty()) {
			LookupForms("Shout", shoutsINI, shouts);
		}
		if (!levSpellsINI.empty()) {
			LookupForms("LevSpell", levSpellsINI, levSpells);
		}
		if (!packagesINI.empty()) {
			LookupForms("Package", packagesINI, packages);
		}
		if (!outfitsINI.empty()) {
			LookupForms("Outfit", outfitsINI, outfits);
		}
		if (!keywordsINI.empty()) {
			LookupForms("Keyword", keywordsINI, keywords);
		}
		if (!deathItemsINI.empty()) {
			LookupForms("DeathItem", deathItemsINI, deathItems);
		}
	}
	return !spells.empty() || !perks.empty() || !items.empty() || !shouts.empty() || !levSpells.empty() || !packages.empty() || !outfits.empty() || !keywords.empty() || !deathItems.empty();
}


void ApplyNPCRecords(RE::TESNPC& actorbase)
{
	ForEachForm<RE::BGSKeyword>(actorbase, keywords, [&](const FormCountPair<RE::BGSKeyword> a_keywordsPair) {
		const auto keyword = a_keywordsPair.first;
		if (keyword && !HasApplicableKeyword(actorbase, keyword->formEditorID)) {
			return actorbase.AddKeyword(keyword);
		}
		return false;
	});

	ForEachForm<RE::SpellItem>(actorbase, spells, [&](const FormCountPair<RE::SpellItem> a_spellPair) {
		if (const auto spell = a_spellPair.first; spell) {
			auto actorEffects = actorbase.GetSpellList();
			return actorEffects && actorEffects->AddSpell(spell);
		}
		return false;
	});

	ForEachForm<RE::BGSPerk>(actorbase, perks, [&](const FormCountPair<RE::BGSPerk> a_perkPair) {
		const auto perk = a_perkPair.first;
		return perk && actorbase.AddPerk(perk, 1);
	});

	ForEachForm<RE::TESShout>(actorbase, shouts, [&](const FormCountPair<RE::TESShout> a_shoutPair) {
		if (const auto shout = a_shoutPair.first; shout) {
			auto actorEffects = actorbase.GetSpellList();
			return actorEffects && actorEffects->AddShout(shout);
		}
		return false;
	});

	ForEachForm<RE::TESLevSpell>(actorbase, levSpells, [&](const FormCountPair<RE::TESLevSpell> a_levSpellPair) {
		if (const auto levSpell = a_levSpellPair.first; levSpell) {
			auto actorEffects = actorbase.GetSpellList();
			return actorEffects && actorEffects->AddLevSpell(levSpell);
		}
		return false;
	});

	ForEachForm<RE::BGSOutfit>(actorbase, outfits, [&](const FormCountPair<RE::BGSOutfit> a_outfitsPair) {
		if (const auto outfit = a_outfitsPair.first; outfit) {
			actorbase.defaultOutfit = outfit;
			return true;
		}
		return false;
	});

	ForEachForm<RE::TESBoundObject>(actorbase, items, [&](const FormCountPair<RE::TESBoundObject> a_itemPair) {
		const auto& [item, count] = a_itemPair;
		return item && AddItem(actorbase, item, count);
	});

	ForEachForm<RE::TESLevItem>(actorbase, deathItems, [&](const FormCountPair<RE::TESLevItem> a_deathItemsPair) {
		if (const auto deathItem = a_deathItemsPair.first; deathItem) {
			actorbase.deathItem = deathItem;
			return true;
		}
		return false;
	});

	ForEachForm<RE::TESPackage>(actorbase, packages, [&](const FormCountPair<RE::TESPackage> a_packagePair) {
		if (const auto package = a_packagePair.first; package) {
			auto& packagesList = actorbase.aiPackages.packages;
			if (std::find(packagesList.begin(), packagesList.end(), package) == packagesList.end()) {
				packagesList.push_front(package);
				auto packageList = actorbase.defaultPackList;
				if (packageList && !packageList->HasForm(package)) {
					packageList->AddForm(package);
				}
				return true;
			}
		}
		return false;
	});
}

void ApplyToUniqueNPCs()
{
	if (auto dataHandler = RE::TESDataHandler::GetSingleton(); dataHandler) {
		for (const auto& actorbase : dataHandler->GetFormArray<RE::TESNPC>()) {
			if (actorbase && !actorbase->IsPlayer()) {
				ApplyNPCRecords(*actorbase);
			}
		}

		logger::info("{:*^30}", "RESULT");

		auto const totalNPCs = dataHandler->GetFormArray<RE::TESNPC>().size();
		if (!keywords.empty()) {
			ListNPCCount("Keywords", keywords, totalNPCs);
		}
		if (!spells.empty()) {
			ListNPCCount("Spells", spells, totalNPCs);
		}
		if (!perks.empty()) {
			ListNPCCount("Perks", perks, totalNPCs);
		}
		if (!items.empty()) {
			ListNPCCount("Items", items, totalNPCs);
		}
		if (!shouts.empty()) {
			ListNPCCount("Shouts", shouts, totalNPCs);
		}
		if (!levSpells.empty()) {
			ListNPCCount("LevSpells", levSpells, totalNPCs);
		}
		if (!packages.empty()) {
			ListNPCCount("Packages", packages, totalNPCs);
		}
		if (!outfits.empty()) {
			ListNPCCount("Outfits", outfits, totalNPCs);
		}
		if (!deathItems.empty()) {
			ListNPCCount("DeathItems", deathItems, totalNPCs);
		}
	}
}


class LeveledActor
{
public:
	struct VTableSlot
	{
		REL::RelocationID vtable;
		std::size_t seSlot;
		std::size_t aeSlot;
	};
	static constexpr VTableSlot inventorySlot{ RELOCATION_ID(261397, 207886), 0x84, 0x84 };

	static void Hook()
	{
		REL::Relocation<std::uintptr_t> vtable{ inventorySlot.vtable };
		_SetObjectReference = vtable.write_vfunc(REL::Relocate(inventorySlot.seSlot, inventorySlot.aeSlot), SetObjectReference);

		logger::info("Hooked leveled actor init");
	}

private:
	static void SetObjectReference(RE::Character* a_this, RE::TESBoundObject* a_object)
	{
		_SetObjectReference(a_this, a_object);
		if (const auto actorbase = a_this->GetActorBase(); actorbase) {
			if (const auto baseTemplate = actorbase->baseTemplateForm; baseTemplate && baseTemplate->Is(RE::FormType::LeveledNPC)) {
				ForEachForm<RE::BGSOutfit>(*actorbase, outfits, [&](const FormCountPair<RE::BGSOutfit> a_outfitsPair) {
					if (const auto outfit = a_outfitsPair.first; outfit) {
						actorbase->defaultOutfit = outfit;
						return true;
					}
					return false;
				});

				ForEachForm<RE::TESBoundObject>(*actorbase, items, [&](const FormCountPair<RE::TESBoundObject> a_itemPair) {
					const auto& [item, count] = a_itemPair;
					return item && AddItem(*actorbase, item, count);
				});					
			}
		}
	}
	static inline REL::Relocation<decltype(SetObjectReference)> _SetObjectReference;
};


void OnInit(SKSE::MessagingInterface::Message* a_msg)
{
	switch (a_msg->type) {
	case SKSE::MessagingInterface::kDataLoaded:
		{
			if (LookupAllForms()) {
				logger::info("{:*^30}", "PROCESSING");

				logger::info("	Adding {}/{} spell(s)", spells.size(), spellsINI.size());
				logger::info("	Adding {}/{} perks(s)", perks.size(), perksINI.size());
				logger::info("	Adding {}/{} items(s)", items.size(), itemsINI.size());
				logger::info("	Adding {}/{} shouts(s)", shouts.size(), shoutsINI.size());
				logger::info("	Adding {}/{} leveled spell(s)", levSpells.size(), levSpellsINI.size());
				logger::info("	Adding {}/{} package(s)", packages.size(), packagesINI.size());
				logger::info("	Adding {}/{} outfits(s)", outfits.size(), outfitsINI.size());
				logger::info("	Adding {}/{} keywords(s)", keywords.size(), keywordsINI.size());
				logger::info("	Adding {}/{} death item(s)", deathItems.size(), deathItemsINI.size());

				ApplyToUniqueNPCs();
				LeveledActor::Hook();
			}
		}
		break;
	default:
		break;
	}
}


void InitLog()
{
	auto path = logger::log_directory().value() / "po3_SpellPerkItemDistributor.log";
	auto log = spdlog::basic_logger_mt("global log", path.string(), true);
	log->flush_on(spdlog::level::info);
	log->set_level(spdlog::level::info);
	set_default_logger(log);
	spdlog::set_pattern("[%H:%M:%S] [%l] %v");
	logger::info("po3_SpellPerkItemDistributor v{}", SPID_VERSION_VERSTRING);
}


SKSEPluginLoad(const SKSE::LoadInterface* a_skse)
{
	try {
		SKSE::Init(a_skse);
		InitLog();
		logger::info("SpellPerkItem Distributor loaded");

		if (ReadINIs()) {
			auto messaging = SKSE::GetMessagingInterface();
			if (!messaging->RegisterListener("SKSE", OnInit)) {
				return false;
			}
		}
	} catch (const std::exception& e) {
		logger::critical("{}", e.what());
		return false;
	} catch (...) {
		logger::critical("caught unknown exception");
		return false;
	}

	return true;
}
