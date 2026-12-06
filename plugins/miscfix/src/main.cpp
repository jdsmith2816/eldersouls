// MiscFix: serializes every call of one MagicTarget function behind a single lock, so two
// threads cannot update the same ScriptEffect list at once (the Wonders of Weather crash).

namespace
{
	using Target = void(RE::MagicTarget*, float);
	constinit REL::Relocation<Target> g_target;

	std::recursive_mutex g_lock;

	void Locked(RE::MagicTarget* a_this, float a_arg)
	{
		std::scoped_lock guard(g_lock);
		g_target(a_this, a_arg);
	}

	struct CallSite
	{
		REL::RelocationID function;
		std::ptrdiff_t    seOffset;
		std::ptrdiff_t    aeOffset;
		std::uint8_t      opcode;  // 0xE8 call, 0xE9 tail jump
	};

	// Every caller of the target in 1.5.97 and 1.6.1170; a caller missing here runs unlocked.
	// tools/re/audit_ids.py checks that the list is complete.
	constexpr CallSite kCallSites[]{
		{ RELOCATION_ID(33919, 34716), 0x24, 0x24, 0xE8 },
		{ RELOCATION_ID(37831, 38785), 0x15C, 0x168, 0xE8 },
		{ RELOCATION_ID(39410, 40485), 0x158, 0x15B, 0xE8 },
		{ RELOCATION_ID(39618, 40704), 0x23, 0x23, 0xE9 },
	};

	bool PointsAtTarget(std::uintptr_t a_site, std::uint8_t a_opcode)
	{
		const auto bytes = reinterpret_cast<const std::uint8_t*>(a_site);
		if (bytes[0] != a_opcode) {
			return false;
		}
		const auto rel = *reinterpret_cast<const std::int32_t*>(a_site + 1);
		return a_site + 5 + rel == g_target.address();
	}

	void Install()
	{
		g_target = REL::Relocation<Target>{ RELOCATION_ID(33743, 34527) };
		auto& trampoline = SKSE::GetTrampoline();
		for (const auto& site : kCallSites) {
			const auto address = site.function.address() + REL::Relocate(site.seOffset, site.aeOffset);
			if (!PointsAtTarget(address, site.opcode)) {
				logger::error("Call site {:X} does not reach the expected function; MiscFix is not installed.", address - REL::Module::get().base());
				return;
			}
		}
		for (const auto& site : kCallSites) {
			const auto address = site.function.address() + REL::Relocate(site.seOffset, site.aeOffset);
			if (site.opcode == 0xE8) {
				trampoline.write_call<5>(address, Locked);
			} else {
				trampoline.write_branch<5>(address, Locked);
			}
		}
		logger::info("Locked {} call sites.", std::size(kCallSites));
	}
}

SKSEPluginLoad(const SKSE::LoadInterface* a_skse)
{
	SKSE::Init(a_skse, { .trampoline = true, .trampolineSize = 14 * std::size(kCallSites) });
	Install();
	return true;
}
