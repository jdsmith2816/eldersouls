#pragma once

#include "MainThreadQueue.h"
#include <functional>

namespace DeathTasks
{
	inline auto& queue = *new ES::MainThreadQueue<std::function<void()>>;
}
