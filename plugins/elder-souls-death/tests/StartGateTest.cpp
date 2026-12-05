// The LAL chargen gate and the no-pack MQ101 fallback. Every build of elder-souls-death runs it first.
#include "StartGate.h"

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
}

int main()
{
	// Chargen not completed.
	Expect(StartGate::Active(true, false, false, false, true, false, false, false), "unfinished chargen blocks");
	// Chargen completed, not the Helgen stage.
	Expect(!StartGate::Active(true, false, true, false, true, false, false, false), "completed chargen does not block");
	// Quest form missing: keep waiting.
	Expect(StartGate::Active(true, true, false, false, true, false, false, false), "missing chargen quest blocks");
	// Helgen: stage 20 done and MQ101 not completed.
	Expect(StartGate::Active(false, false, true, true, true, true, false, false), "Helgen waits for MQ101");
	// Helgen released.
	Expect(!StartGate::Active(false, false, true, true, true, true, false, true), "completed MQ101 releases Helgen");
	// Stage 20 not done, so the Helgen clause is idle even if MQ101 is open.
	Expect(!StartGate::Active(false, false, true, true, false, true, false, false), "Helgen clause needs stage 20");
	// Missing MQ101 stays closed.
	Expect(StartGate::Active(false, false, true, true, true, true, true, false), "missing MQ101 keeps Helgen closed");

	if (failures) return 1;
	std::printf("Start gate: chargen until completed, Helgen until MQ101 completed\n");
	return 0;
}
