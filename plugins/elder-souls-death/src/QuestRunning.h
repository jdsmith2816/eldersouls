#pragma once

#include <cstdint>

// Papyrus Quest.IsRunning on 1.6.1170 (AE 56727, bound in AE 56688+0x7D4): the quest is enabled, is not waiting on a
// start-up stage, and has no queued promote task. CommonLibSSE-NG's TESQuest::IsRunning only rules out a stopping
// quest, so it is true for every stopped quest.
constexpr std::uint16_t kQuestEnabled = 1 << 0, kQuestStageWait = 1 << 7;

constexpr bool PapyrusQuestRunning(std::uint16_t flags, bool promoting)
{
	return (flags & kQuestEnabled) && !(flags & kQuestStageWait) && !promoting;
}
