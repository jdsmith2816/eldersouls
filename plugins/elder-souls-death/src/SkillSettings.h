#pragma once

#include "RE/A/ActorValueList.h"
#include "RE/G/GameSettingCollection.h"

#include <SimpleIni.h>

// Data-load application of [Gold] bSkillTraining. On is the Classic default: the 15 trained
// skills gain no use experience, lockpicking grants none, and trainers sell none. Off leaves
// the winning records alone, so skills gain from use and trainers sell training.
namespace SkillSettings
{
	inline void Apply()
	{
		CSimpleIniA ini;
		ini.SetUnicode();
		const auto loaded = ini.LoadFile("Data/SKSE/Plugins/ElderSoulsDeath.ini");
		const bool enabled = loaded < 0 || ini.GetBoolValue("Gold", "bSkillTraining", true);
		if (!enabled) {
			logger::info("bSkillTraining=0: use experience and trainers stay with the winning records");
			return;
		}

		constexpr RE::ActorValue skills[] = {
			RE::ActorValue::kOneHanded, RE::ActorValue::kTwoHanded, RE::ActorValue::kArchery,
			RE::ActorValue::kBlock, RE::ActorValue::kHeavyArmor, RE::ActorValue::kLightArmor,
			RE::ActorValue::kPickpocket, RE::ActorValue::kLockpicking, RE::ActorValue::kSneak,
			RE::ActorValue::kSpeech, RE::ActorValue::kAlteration, RE::ActorValue::kConjuration,
			RE::ActorValue::kDestruction, RE::ActorValue::kIllusion, RE::ActorValue::kRestoration,
		};
		int zeroed = 0;
		for (const auto skill : skills) {
			auto info = RE::ActorValueList::GetActorValueInfo(skill);
			if (info && info->skill) {
				info->skill->useMult = 0.0F;
				++zeroed;
			}
		}

		auto settings = RE::GameSettingCollection::GetSingleton();
		constexpr const char* lockpick[] = {
			"fSkillUsageLockPickBroken", "fSkillUsageLockPickVeryEasy", "fSkillUsageLockPickEasy",
			"fSkillUsageLockPickAverage", "fSkillUsageLockPickHard", "fSkillUsageLockPickVeryHard",
		};
		int settingsZeroed = 0;
		if (settings) {
			for (const auto name : lockpick) {
				if (auto setting = settings->GetSetting(name)) {
					setting->SetFloat(0.0F);
					++settingsZeroed;
				}
			}
			if (auto training = settings->GetSetting("iTrainingNumAllowedPerLevel")) {
				training->SetInteger(0);
				++settingsZeroed;
			}
		}
		logger::info("bSkillTraining=1: use multipliers zeroed {}, trainer settings zeroed {}", zeroed, settingsZeroed);
	}
}
