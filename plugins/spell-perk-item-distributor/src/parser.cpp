#include "main.h"

namespace UTIL
{
	auto splitTrimmedString(const std::string& a_str, const bool a_trim, const std::string& a_delimiter) -> std::vector<std::string>
	{
		if (!a_str.empty() && a_str.find("NONE"sv) == std::string::npos) {
			if (!is_only_space(a_str)) {
				auto split_strs = split(a_str, a_delimiter);
				if (a_trim) {
					for (auto& split_str : split_strs) {
						trim(split_str);
					}
				}
				return split_strs;
			}
		}
		return std::vector<std::string>();
	}
}

auto GetINIData(const std::string& a_value) -> INIData
{
	using TYPE = INI_TYPE;
	namespace STRING = SKSE::stl::string;

	auto sections = STRING::split(a_value, "|");
	for (auto& section : sections) {
		STRING::trim(section);
	}

	INIData data;
	auto& [formIDPair_ini, strings_ini, filterIDs_ini, level_ini, gender_ini, itemCount_ini, chance_ini] = data;

	//[FORMID/ESP] / string
	std::variant<FormIDPair, std::string> item_ID;
	try {
		auto& formSection = sections.at(TYPE::kFormID);
		if (formSection.find(" - ") != std::string::npos) {
			FormIDPair pair;

			auto formIDpair = STRING::split(formSection, " - ");
			auto espStr = formIDpair.at(TYPE::kESP);

			//FIX FOR MODS WITH "-" CHARACTERS
			auto const size = formIDpair.size();
			if (size > 2) {
				for (size_t i = 2; i < size; i++) {
					espStr += " - " + formIDpair[i];
				}
			}

			pair.first = std::stoul(formIDpair.at(TYPE::kFormID), nullptr, 16);
			pair.second = espStr;

			item_ID.emplace<FormIDPair>(pair);
		} else {
			item_ID.emplace<std::string>(formSection);
		}
	} catch (...) {
		FormIDPair pair = { 0, "Skyrim.esm" };
		item_ID.emplace<FormIDPair>(pair);
	}
	formIDPair_ini = item_ID;

	//KEYWORDS
	try {
		auto& [strings, strings_NOT] = strings_ini;

		auto split_str = UTIL::splitTrimmedString(sections.at(TYPE::kStrings), false);
		for (auto& str : split_str) {
			auto it = str.find("NOT"sv);
			if (it != std::string::npos) {
				str.erase(it, 3);
				strings_NOT.emplace_back(STRING::trim(str));
			} else {
				strings.emplace_back(STRING::trim(str));
			}
		}
	} catch (...) {
	}

	//FILTER FORMS
	try {
		auto& [filterIDs, filterIDs_NOT] = filterIDs_ini;

		auto split_IDs = UTIL::splitTrimmedString(sections.at(TYPE::kFilterIDs), false);
		for (auto& IDs : split_IDs) {
			auto it = IDs.find("NOT"sv);
			if (it != std::string::npos) {
				IDs.erase(it, 3);
				filterIDs_NOT.emplace_back(std::stoul(IDs, nullptr, 16));
			} else {
				filterIDs.emplace_back(std::stoul(IDs, nullptr, 16));
			}
		}
	} catch (...) {
	}

	//LEVEL
	ActorLevel actorLevelPair = { ACTOR_LEVEL::MAX, ACTOR_LEVEL::MAX };
	SkillLevel skillLevelPair = { SKILL_LEVEL::TYPE_MAX, { SKILL_LEVEL::VALUE_MAX, SKILL_LEVEL::VALUE_MAX } };
	try {
		auto split_levels = UTIL::splitTrimmedString(sections.at(TYPE::kLevel), false);
		for (auto& levels : split_levels) {
			if (levels.find('(') != std::string::npos) {
				auto sanitizedLevel = STRING::remove_non_alphanumeric(levels);
				auto skills = STRING::split(sanitizedLevel, " ");
				if (!skills.empty()) {
					if (skills.size() > 2) {
						auto type = STRING::lexical_cast<std::uint32_t>(skills.at(S_LEVEL::kType));
						auto minLevel = STRING::lexical_cast<std::uint8_t>(skills.at(S_LEVEL::kMin));
						auto maxLevel = STRING::lexical_cast<std::uint8_t>(skills.at(S_LEVEL::kMax));
						skillLevelPair = { type, { minLevel, maxLevel } };
					} else {
						auto type = STRING::lexical_cast<std::uint32_t>(skills.at(S_LEVEL::kType));
						auto minLevel = STRING::lexical_cast<std::uint8_t>(skills.at(S_LEVEL::kMin));
						skillLevelPair = { type, { minLevel, SKILL_LEVEL::VALUE_MAX } };
					}
				}
			} else {
				auto split_level = split(levels, "/");
				if (split_level.size() > 1) {
					auto minLevel = STRING::lexical_cast<std::uint16_t>(split_level.at(A_LEVEL::kMin));
					auto maxLevel = STRING::lexical_cast<std::uint16_t>(split_level.at(A_LEVEL::kMax));
					actorLevelPair = { minLevel, maxLevel };
				} else {
					auto level = STRING::lexical_cast<std::uint16_t>(levels);
					actorLevelPair = { level, ACTOR_LEVEL::MAX };
				}
			}
		}
	} catch (...) {
	}
	level_ini = { actorLevelPair, skillLevelPair };

	//GENDER
	gender_ini = RE::SEX::kNone;
	try {
		auto genderStr = sections.at(TYPE::kGender);
		if (!genderStr.empty() && genderStr.find("NONE"sv) == std::string::npos) {
			genderStr.erase(remove(genderStr.begin(), genderStr.end(), ' '), genderStr.end());
			if (genderStr == "M") {
				gender_ini = RE::SEX::kMale;
			} else if (genderStr == "F") {
				gender_ini = RE::SEX::kFemale;
			} else {
				gender_ini = static_cast<RE::SEX>(STRING::lexical_cast<std::uint32_t>(sections.at(TYPE::kGender)));
			}
		}
	} catch (...) {
	}

	//ITEMCOUNT
	itemCount_ini = 1;
	try {
		auto itemCountStr = sections.at(TYPE::kItemCount);
		if (!itemCountStr.empty() && itemCountStr.find("NONE"sv) == std::string::npos) {
			itemCount_ini = static_cast<ItemCount>(STRING::lexical_cast<std::uint32_t>(itemCountStr));
		}
	} catch (...) {
	}

	//CHANCE
	chance_ini = 100;
	try {
		auto chanceStr = sections.at(TYPE::kChance);
		if (!chanceStr.empty() && chanceStr.find("NONE"sv) == std::string::npos) {
			chance_ini = STRING::lexical_cast<float>(chanceStr);
		}
	} catch (...) {
	}

	return data;
}


void GetDataFromINI(const CSimpleIniA& ini, const char* a_type, INIDataVec& a_INIDataVec)
{
	CSimpleIniA::TNamesDepend values;
	ini.GetAllValues("", a_type, values);
	values.sort(CSimpleIniA::Entry::LoadOrder());

	logger::info("	{} entries found : {}", a_type, values.size());

	for (auto& value : values) {
		a_INIDataVec.emplace_back(GetINIData(value.pItem));
	}
}
