#include "MainThreadQueue.h"
#include <thread>
#include <Windows.h>

namespace
{
	struct Request
	{
		DWORD producer;
		int value;
	};
	ES::MainThreadQueue<Request> queue;

	void Frame()
	{
		queue.Drain([](const Request& request) {
			logger::info("QUEUEPROBE producer={} consumer={} value={}", request.producer, GetCurrentThreadId(), request.value);
			spdlog::default_logger()->flush();
		});
	}
}

SKSEPluginLoad(const SKSE::LoadInterface* skse)
{
	SKSE::Init(skse, { .trampoline = true, .trampolineSize = 256 });
	if (!ES::InstallMainUpdate(Frame)) return false;
	std::thread([] { queue.Push({ GetCurrentThreadId(), 42 }); }).join();
	return true;
}
