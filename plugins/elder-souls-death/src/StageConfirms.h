#pragma once

#include "RE/T/TESObjectREFR.h"
#include "RE/T/TESQuest.h"
#include "PackLoader.h"

namespace StageConfirms
{
	void DataLoaded(const std::vector<PackLoader::StageConfirm>& specs);
	void Register(RE::BSScript::IVirtualMachine* vm);
}
