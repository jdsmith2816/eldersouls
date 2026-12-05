#pragma once

// A start gate blocks controller initialization while every predicate it carries is true.
// A missing quest counts as not completed, so a pack whose quest did not resolve keeps waiting
// instead of initializing during character creation. With no loaded gate, the caller waits
// until MQ101 is completed.
namespace StartGate
{
	inline bool Active(bool untilCompleted, bool questMissing, bool questCompleted, bool hasStages, bool stageMatched,
		bool endUntilCompleted, bool endMissing, bool endCompleted)
	{
		if (untilCompleted && !questMissing && questCompleted) return false;
		if (hasStages && !stageMatched) return false;
		if (endUntilCompleted && !endMissing && endCompleted) return false;
		return true;
	}
}
