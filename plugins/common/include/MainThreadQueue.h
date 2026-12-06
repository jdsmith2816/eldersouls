#pragma once

#include <REL/Relocation.h>
#include <SKSE/SKSE.h>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <utility>
#include <vector>
#include <xbyak/xbyak.h>

namespace ES
{
	template <class T>
	class MainThreadQueue
	{
	public:
		void Push(T value)
		{
			std::scoped_lock lock(mutex);
			pending.push_back(std::move(value));
		}

		template <class Consumer>
		void Drain(Consumer&& consume)
		{
			{
				std::scoped_lock lock(mutex);
				batch.swap(pending);
			}
			for (auto& value : batch) consume(value);
			batch.clear();
		}

		void Discard()
		{
			std::vector<T> discarded;
			{
				std::scoped_lock lock(mutex);
				discarded.swap(pending);
			}
		}

	private:
		std::mutex mutex;
		std::vector<T> pending;
		std::vector<T> batch;
	};

	inline bool InstallMainUpdate(void (*callback)())
	{
		const auto address = RELOCATION_ID(35565, 36564).address() + REL::Relocate(0x1E, 0x3E);
		if (*reinterpret_cast<const std::uint8_t*>(address) != 0xE8) {
			SKSE::log::error("Main::Update callback is not a call; refusing installation.");
			return false;
		}
		class Stub : public Xbyak::CodeGenerator
		{
		public:
			Stub(std::uintptr_t address, void (*callback)())
			{
				pushfq(); push(rax); push(rcx); push(rdx); push(r8); push(r9); push(r10); push(r11); push(rbx);
				mov(rbx, rsp); sub(rsp, 0x80); and_(rsp, static_cast<std::uint32_t>(-16));
				for (int index = 0; index < 6; ++index) movdqu(ptr[rsp + 0x20 + 16 * index], Xbyak::Xmm(index));
				mov(rax, reinterpret_cast<std::uintptr_t>(callback)); call(rax);
				for (int index = 0; index < 6; ++index) movdqu(Xbyak::Xmm(index), ptr[rsp + 0x20 + 16 * index]);
				mov(rsp, rbx); pop(rbx); pop(r11); pop(r10); pop(r9); pop(r8); pop(rdx); pop(rcx); pop(rax); popfq();
				// Capture the current destination, including any earlier DLL's trampoline.
				jmp(ptr[rip]); dq(address + 5 + *reinterpret_cast<const std::int32_t*>(address + 1)); ready();
			}
		} stub(address, callback);
		auto& trampoline = SKSE::GetTrampoline();
		const auto code = reinterpret_cast<std::uintptr_t>(trampoline.allocate(stub.getSize()));
		std::memcpy(reinterpret_cast<void*>(code), stub.getCode(), stub.getSize());
		trampoline.write_call<5>(address, code);
		return true;
	}
}
