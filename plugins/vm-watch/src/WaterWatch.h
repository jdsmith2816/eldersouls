#pragma once

#include <cstdint>
#include <string>

namespace vmwatch::water
{
	// Hooks the water material's creation and destruction and both calls of the per-frame water normals
	// update (1.6.1170 only). Returns false, changing nothing, when the game's code is not as expected.
	bool Install();

	// The counters as one JSON member, for the DevBench status.
	std::string StatusJson();

	// Updates that wrote through a pointer to a freed water material.
	std::uint64_t StaleWrites();

	// Frees a real water material that a stand-in holder points at and checks that the next update of
	// that holder is reported. The stand-in has no water type, so the game writes nothing.
	std::string SelfTest();
}
