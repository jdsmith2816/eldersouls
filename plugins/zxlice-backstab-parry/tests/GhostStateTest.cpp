#include "GhostState.h"

#include <cstdio>

namespace
{
	int failures{};
	void Expect(bool condition, const char* message)
	{
		if (!condition) { ++failures; std::fprintf(stderr, "FAIL %s\n", message); }
	}
}

int main()
{
	BackstabGhost::State state;
	Expect(!state.Sync(false, false), "idle events do not write ghost state");
	Expect(state.Sync(true, false) == true, "a killmove grants temporary ghost state");
	Expect(!state.Sync(true, true), "repeated killmove events do not reacquire ownership");
	Expect(state.Suspend() == false, "saving removes the plugin's temporary ghost state");
	Expect(!state.Suspend(), "repeated save cleanup does not write again");
	Expect(state.Sync(true, false) == true, "the ongoing killmove resumes protection after saving");
	Expect(state.Sync(false, true) == false, "ending the killmove restores the captured non-ghost state");
	Expect(!state.Reset(), "repeated lifecycle cleanup does not write again");

	Expect(!state.Sync(true, true), "pre-existing ghost state is not acquired by the plugin");
	Expect(!state.Suspend(), "saving does not remove another owner's ghost state");
	Expect(!state.Sync(false, true), "ending a killmove does not remove another owner's ghost state");

	Expect(state.Sync(true, false) == true, "a later session can acquire its own protection");
	Expect(state.Reset() == false, "loading restores protection owned by the old session");
	Expect(!state.Sync(false, true), "a loaded ghost flag is not cleared without ownership evidence");
	Expect(!state.Reset(), "discarded ownership does not survive a second load");

	Expect(state.Sync(true, false) == true, "protection is acquired before a save-load boundary");
	Expect(state.Suspend() == false, "the save sees the captured non-ghost value");
	Expect(!state.Reset(), "loading while save-restored does not write to the next session");
	Expect(!state.Sync(false, true), "save-restored ownership cannot clear a loaded ghost flag");

	Expect(state.Sync(true, false) == true, "protection is acquired before an external save-time grant");
	Expect(state.Suspend() == false, "the plugin releases its grant for serialization");
	Expect(!state.Sync(true, true), "an external grant during the save is preserved instead of reacquired");
	Expect(!state.Sync(false, true), "killmove completion cannot clear the external save-time grant");

	Expect(state.Sync(true, false) == true, "the plugin acquires protection for a save without a later killmove");
	Expect(state.Suspend() == false, "saving releases the plugin's grant");
	Expect(!state.Sync(false, false), "a killmove ending while suspended does not clear an unowned flag");
	Expect(!state.Reset(), "ended suspended ownership leaves no cleanup write");

	if (failures) return 1;
	std::puts("BackStab ghost lifecycle tests passed");
	return 0;
}
