// Checks that the plugin reads a quest as running exactly when Papyrus Quest.IsRunning does. ESDeathNative's
// transformation checks use it to tell a beast-form fast-travel disable from a real one. Every build of
// elder-souls-death runs it first; a failure stops the build.
#include "QuestRunning.h"

#include <cstdio>

namespace
{
	int failures = 0;

	void Expect(bool ok, const char* what)
	{
		if (!ok) {
			++failures;
			std::fprintf(stderr, "FAIL %s\n", what);
		}
	}

	constexpr std::uint16_t kCompleted = 1 << 1, kStartsEnabled = 1 << 4, kRunOnce = 1 << 8, kHasDialogueData = 1 << 15;
	constexpr std::uint16_t kStopStart = 0xFFFF;
}

int main()
{
	Expect(!PapyrusQuestRunning(0, false), "a quest with no flags is stopped");
	Expect(!PapyrusQuestRunning(kRunOnce | kHasDialogueData, false), "a stopped quest with other flags set is not running");
	Expect(!PapyrusQuestRunning(kCompleted | kStartsEnabled, false), "a completed quest that is not enabled is not running");
	Expect(PapyrusQuestRunning(kQuestEnabled, false), "an enabled quest is running");
	Expect(PapyrusQuestRunning(kQuestEnabled | kRunOnce | kHasDialogueData, false), "an enabled quest with other flags set is running");
	Expect(!PapyrusQuestRunning(kQuestEnabled | kQuestStageWait, false), "a quest waiting on its start-up stage is not running yet");
	Expect(!PapyrusQuestRunning(kQuestEnabled, true), "a quest with a queued promote task is not running yet");
	Expect(!PapyrusQuestRunning(kStopStart, false), "a quest mid start or stop is not running");

	if (failures) return 1;
	std::printf("Quest running rule: enabled, no stage wait, no promote task (Papyrus Quest.IsRunning)\n");
	return 0;
}
