// The realm-policy predicates. Every build of elder-souls-death runs it first.
#include "PolicyEval.h"
#include "DungeonKeywords.h"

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
	using PolicyEval::Blocked;
	using PolicyEval::Class;
	using PolicyEval::OwnsRecovery;
	using PolicyEval::Released;
	using PolicyEval::WindowOpen;

	Expect(!Blocked(Class::Returnable, {}), "returnable is never blocked");
	Expect(Blocked(Class::Locked, {}), "locked with no windows is blocked");
	Expect(Blocked(Class::Conditional, {}), "conditional with no windows is blocked");

	const PolicyEval::Window open;
	Expect(Blocked(Class::Conditional, std::span{ &open, 1 }), "an open window blocks");
	Expect(!Blocked(Class::Returnable, std::span{ &open, 1 }), "returnable ignores an open window");

	PolicyEval::Window running;
	running.requireRunning = true;
	Expect(!WindowOpen(running, false), "require_running fails when the quest is stopped");
	running.running = true;
	Expect(WindowOpen(running, false), "require_running passes when the quest is running");

	PolicyEval::Window staged;
	staged.stageMatched = false;
	Expect(!WindowOpen(staged, false), "unmatched start stage keeps the window closed");

	PolicyEval::Window ended;
	ended.hasEnds = true;
	ended.endMatched = true;
	Expect(!WindowOpen(ended, false), "a done end stage closes the window");
	Expect(WindowOpen(ended, true), "residence_release ignores the end stage");
	Expect(!Blocked(Class::Conditional, std::span{ &ended, 1 }), "a closed window does not block");

	PolicyEval::Window residence = ended;
	residence.residenceRelease = true;
	Expect(Blocked(Class::Conditional, std::span{ &residence, 1 }), "residence_release still blocks after the end stage");

	PolicyEval::Window door;
	door.hasDoor = true;
	Expect(!WindowOpen(door, false), "an unlocked door keeps the window closed");
	door.doorLocked = true;
	Expect(WindowOpen(door, false), "a locked door opens the window");

	// A locked domain is always blocked, so allow_after_release cannot release it. That matches the
	// generated Papyrus: Released is end-stage-done AND NOT DomainBlocked.
	Expect(!Released(false, true, Class::Locked, {}), "no release flag stays unreleased");
	Expect(!Released(true, false, Class::Conditional, std::span{ &ended, 1 }), "release needs an end stage");
	Expect(!Released(true, true, Class::Locked, {}), "a locked domain stays blocked, so it is not released");
	Expect(Released(true, true, Class::Conditional, std::span{ &ended, 1 }), "a closed conditional window releases");
	Expect(!Released(true, true, Class::Conditional, std::span{ &open, 1 }), "an open window is not released");

	Expect(!OwnsRecovery(false, false, false), "no owner");
	Expect(OwnsRecovery(true, false, false), "a global owner is enough");
	Expect(OwnsRecovery(false, true, true), "the domain alias owns recovery");
	Expect(!OwnsRecovery(false, true, false), "a domain owner whose alias is not the player does not own recovery");
	Expect(IsDungeonEditorId("LocTypeDungeon"), "dungeon keyword");
	Expect(IsDungeonEditorId("LocTypeDwarvenAutomaton"), "dwarven fragment");
	Expect(!IsDungeonEditorId("LocTypePlayerHouse"), "player house is not a dungeon keyword");
	Expect(!IsDungeonEditorId("LocTypeDwemer"), "dwemer is not the dwarven fragment");

	if (failures) return 1;
	std::printf("Policy eval: blocked, released, and recovery match the Papyrus predicates\n");
	return 0;
}
