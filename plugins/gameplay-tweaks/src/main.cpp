#include <xbyak/xbyak.h>
#include <algorithm>
#include <array>
#include <bit>
#include <charconv>
#include <cctype>
#include <cstring>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <map>
#include <vector>

namespace
{
	struct Settings
	{
		bool heal{}, sleep{}, potion{}, head{}, detection{}, training{};
		std::int64_t levelMask{ 7 }, restMask{ 7 };
		double seconds{ 0.5 }, multiplier{ 1.0 };
		bool regular{ true }, fix{};
		double hmin{}, hmax{ 95 }, vmin{}, vmax{ 80 }, distance{ 50 };
		bool sneak{ true }, invis{ true }, bleed{}, favor{}, playerGate{ true }, noCombat{ true }, cheat{}, weapon{}, notSneaking{};
		std::string disableGlobal, faction;
	} g;

	std::string Trim(std::string s)
	{
		const auto first = s.find_first_not_of(" \t\r\n");
		return first == std::string::npos ? "" : s.substr(first, s.find_last_not_of(" \t\r\n") - first + 1);
	}
	std::string Lower(std::string s)
	{
		for (auto& c : s) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
		return s;
	}
	bool ReadSettings()
	{
		std::map<std::string, bool*> booleans;
		std::map<std::string, double*> numbers;
		std::map<std::string, std::int64_t*> integers;
		std::map<std::string, std::string*> strings;
		auto b = [&](const char* k, bool& v) { booleans.emplace(Lower(k), &v); };
		auto n = [&](const char* k, double& v) { numbers.emplace(Lower(k), &v); };
		b("DisableAutoFullHeal.Enabled", g.heal); b("FasterSleepwaitMenu.Enabled", g.sleep);
		b("PlayerCreatedPotionCostChange.Enabled", g.potion); b("PlayerHeadTracking.Enabled", g.head);
		b("TeammateDetection.Enabled", g.detection); b("TrainingGoldDisappearsFromNPC.Enabled", g.training);
		integers.emplace("disableautofullheal.disableonlevelup", &g.levelMask);
		integers.emplace("disableautofullheal.disableonrest", &g.restMask);
		n("FasterSleepwaitMenu.SecondsPerHour", g.seconds); n("PlayerCreatedPotionCostChange.CostMultiplier", g.multiplier);
		b("PlayerHeadTracking.OnlyRegularThirdPerson", g.regular); b("PlayerHeadTracking.DisableAndFixMode", g.fix);
		n("PlayerHeadTracking.HorizontalMinAngle", g.hmin); n("PlayerHeadTracking.HorizontalMaxAngle", g.hmax);
		n("PlayerHeadTracking.VerticalMinAngle", g.vmin); n("PlayerHeadTracking.VerticalMaxAngle", g.vmax);
		n("PlayerHeadTracking.IFPVCompatibilityDistance", g.distance);
		b("TeammateDetection.TeammateUndetectableWhenSneaking", g.sneak);
		b("TeammateDetection.TeammateUndetectableWhenInvis", g.invis);
		b("TeammateDetection.TeammateUndetectableWhenBleedout", g.bleed);
		b("TeammateDetection.TeammateUndetectableWhenFavor", g.favor);
		b("TeammateDetection.TeammateUndetectableIfPlayerIs", g.playerGate);
		b("TeammateDetection.TeammateUndetectableNoCombat", g.noCombat);
		b("TeammateDetection.TeammateUndetectableCheat", g.cheat);
		b("TeammateDetection.TeammateRequiresWeaponOut", g.weapon);
		b("TeammateDetection.TeammateRequiresNotSneaking", g.notSneaking);
		strings.emplace("playerheadtracking.disableglobal", &g.disableGlobal);
		strings.emplace("teammatedetection.undetectablefaction", &g.faction);
		std::ifstream input("Data/NetScriptFramework/Plugins/GamePlayTweaks.config.txt");
		if (!input) logger::warn("Original config not found; all features default to disabled.");
		std::string line;
		while (std::getline(input, line)) {
			line = Trim(line);
			if (line.empty() || line.front() == '#') continue;
			// NetScriptFramework config lines need whitespace between the key and '='; key=value is skipped.
			const auto split = line.find_first_of(" \t");
			if (split == std::string::npos) continue;
			const auto key = Lower(line.substr(0, split));
			auto value = Trim(line.substr(split));
			if (value.empty() || value.front() != '=') continue;
			value = Trim(value.substr(1));
			bool valid = true;
			if (auto it = booleans.find(key); it != booleans.end()) {
				const auto text = Lower(value);
				if (text == "true" || text == "t" || text == "yes" || text == "y" || text == "1") *it->second = true;
				else if (text == "false" || text == "f" || text == "no" || text == "n" || text == "0") *it->second = false;
				else valid = false;
			} else if (auto num = numbers.find(key); num != numbers.end()) {
				double parsed{};
				const auto* last = value.data() + value.size();
				if (const auto [end, error] = std::from_chars(value.data(), last, parsed); error == std::errc{} && end == last) *num->second = parsed;
				else valid = false;
			} else if (auto integer = integers.find(key); integer != integers.end()) {
				char* end{};
				const auto parsed = std::strtoll(value.c_str(), &end, 10);
				if (end != value.c_str() && *end == '\0') *integer->second = parsed;
				else valid = false;
			} else if (auto str = strings.find(key); str != strings.end()) {
				if (value.size() >= 2 && ((value.front() == '"' && value.back() == '"') || (value.front() == '\'' && value.back() == '\''))) value = value.substr(1, value.size() - 2);
				*str->second = value;
			} else continue;
			if (!valid) logger::warn("Invalid {} value {}; retaining previous/default value.", key, value);
		}
		for (const auto& [key, ptr] : booleans) logger::info("{} = {}", key, *ptr);
		for (const auto& [key, ptr] : numbers) logger::info("{} = {}", key, *ptr);
		for (const auto& [key, ptr] : integers) logger::info("{} = {}", key, *ptr);
		for (const auto& [key, ptr] : strings) logger::info("{} = '{}'", key, *ptr);
		if ((g.heal && (g.restMask & 7) != 0) || (g.head && !g.disableGlobal.empty()) ||
			(g.detection && (!g.faction.empty() || g.favor || g.cheat || g.weapon || g.notSneaking))) {
			logger::error("Configuration enables a branch outside the Elder Souls recreation scope; refusing all patches.");
			return false;
		}
		return true;
	}

	struct Context
	{
		std::uintptr_t r15, r14, r13, r12, r11, r10, r9, r8, rdi, rsi, rbp, rbx, rdx, rcx, rax, flags;
		std::uintptr_t Stack() const { return reinterpret_cast<std::uintptr_t>(this) + sizeof(Context); }
	};
	static_assert(sizeof(Context) == 128);
	using Callback = void (*)(Context&);

	struct Continuation
	{
		std::uintptr_t target{};
		bool sourceCall{};
	};

	bool Executable(std::uintptr_t address, std::size_t length, bool external = false)
	{
		MEMORY_BASIC_INFORMATION info{};
		if (!VirtualQuery(reinterpret_cast<const void*>(address), &info, sizeof(info)) || info.State != MEM_COMMIT ||
			(info.Protect & (PAGE_GUARD | PAGE_NOACCESS)) != 0 ||
			(info.Protect & (PAGE_EXECUTE | PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY)) == 0) return false;
		const auto end = reinterpret_cast<std::uintptr_t>(info.BaseAddress) + info.RegionSize;
		return address <= end && length <= end - address && (!external || reinterpret_cast<std::uintptr_t>(info.AllocationBase) != REL::Module::get().base());
	}

	Continuation ExistingHook(std::uintptr_t site)
	{
		const auto* code = reinterpret_cast<const std::uint8_t*>(site);
		std::uintptr_t target{};
		if (code[0] == 0xE8 || code[0] == 0xE9) target = site + 5 + *reinterpret_cast<const std::int32_t*>(site + 1);
		else if (code[0] == 0xFF && code[1] == 0x25) {
			const auto slot = site + 6 + *reinterpret_cast<const std::int32_t*>(site + 2);
			SIZE_T read{};
			if (!ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<const void*>(slot), &target, sizeof(target), &read) || read != sizeof(target)) return {};
		} else return {};
		if (code[0] != 0xE8) return Executable(target, 1, true) ? Continuation{ target } : Continuation{};
		// The framework dispatcher looks up each hook by the source call's return address.
		if (REL::Module::IsAE() || !GetModuleHandleW(L"NetScriptFramework.Runtime.dll") || !Executable(target, 13)) return {};
		const auto* entry = reinterpret_cast<const std::uint8_t*>(target);
		if (entry[0] != 0x51 || entry[1] != 0x48 || entry[2] != 0xB9 || entry[11] != 0xFF || entry[12] != 0xE1) return {};
		const auto dispatcher = *reinterpret_cast<const std::uintptr_t*>(entry + 3);
		if (!Executable(dispatcher, 4, true) || std::memcmp(reinterpret_cast<const void*>(dispatcher), "\x50\x52\x48\xB9", 4) != 0) return {};
		return { target, true };
	}

	class Stub : public Xbyak::CodeGenerator
	{
	public:
		Stub(std::uintptr_t site, std::size_t length, Callback callback, bool callSite = false, Continuation chain = {}) : CodeGenerator(1024)
		{
			Xbyak::Label next, sourceReturn;
			pushfq();
			for (int reg : { 0, 1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15 }) push(Xbyak::Reg64(reg));
			mov(r12, rsp); and_(rsp, 0xFFFFFFF0u); sub(rsp, 0x80);
			for (int i = 0; i < 6; ++i) movdqu(ptr[rsp + 0x20 + i * 16], Xbyak::Xmm(i));
			mov(rcx, r12); mov(rax, reinterpret_cast<std::uintptr_t>(callback)); call(rax);
			for (int i = 0; i < 6; ++i) movdqu(Xbyak::Xmm(i), ptr[rsp + 0x20 + i * 16]);
			mov(rsp, r12);
			for (int reg : { 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 3, 2, 1, 0 }) pop(Xbyak::Reg64(reg));
			popfq();
			// A call site is rewritten as a call, so jumping to its current callee returns to the site and keeps a hook already there chained.
			if (!callSite && !chain.target) db(reinterpret_cast<const std::uint8_t*>(site), length);
			if (!callSite && chain.sourceCall) push(qword[rip + sourceReturn]);
			jmp(ptr[rip + next]);
			L(next); dq(chain.target ? chain.target : (callSite ? site + 5 + *reinterpret_cast<const std::int32_t*>(site + 1) : site + length));
			if (!callSite && chain.sourceCall) { L(sourceReturn); dq(site + 5); }
			ready();
		}
	};
	std::vector<std::unique_ptr<Xbyak::CodeGenerator>> stubs;

	std::int32_t HeadState{};
	RE::NiPoint3 HeadTarget{};
	void Frame(Context&)
	{
		auto* main = RE::Main::GetSingleton();
		auto* ui = RE::UI::GetSingleton();
		static REL::Relocation<const std::uint8_t*> globalPause{ RELOCATION_ID(516935, 403437) };
		if (!main || main->GetRuntimeData().freezeTime || *globalPause || (ui && ui->GameIsPaused())) HeadState |= 2;
		else if (HeadState & 2) HeadState = (HeadState & ~2) | 4;
	}
	RE::NiAVObject* Eye(RE::TESObjectREFR* ref)
	{
		auto* root = ref ? ref->Get3D() : nullptr;
		if (!root) return nullptr;
		auto* eye = root->GetObjectByName("NPCEyeBone");
		return eye ? eye : root->GetObjectByName("NPC Head [Head]");
	}
	void Camera(Context& ctx)
	{
		auto* player = RE::PlayerCharacter::GetSingleton();
		auto* camera = reinterpret_cast<RE::TESCamera*>(REL::Module::IsAE() ? ctx.rbx : ctx.rdi);
		bool success = false, hard = g.fix;
		do {
			if (hard || camera != RE::PlayerCamera::GetSingleton() || !camera->currentState) break;
			const auto id = static_cast<std::uint32_t>(camera->currentState->id);
			if (id != 3 && id != 9 && (g.regular || id != 8)) { hard = true; break; }
			auto* third = skyrim_cast<RE::ThirdPersonState*>(camera->currentState.get());
			if (!third || !player) break;
			if ((static_cast<std::uint32_t>(player->AsActorState()->actorState1.meleeAttackState) & 8) != 0) { hard = true; break; }
			for (int i = 0; i != 3; ++i) {
				auto* caster = player->GetMagicCaster(static_cast<RE::MagicSystem::CastingSource>(i));
				if (caster) { const auto state = static_cast<std::uint32_t>(caster->state.underlying()); if (state == 2 || state == 3 || state == 6) hard = true; }
			}
			if (hard) break;
			auto furniture = player->GetOccupiedFurniture().get();
			if (furniture && furniture->GetBaseObject()) {
				constexpr std::array names{ "isPickaxeTable", "isPickaxeWall", "isPickaxeFloor", "FurnitureWoodChoppingBlock", "FurnitureResourceObjectSawmill", "isCartTravelPlayer" };
				if (auto* keywords = skyrim_cast<RE::BGSKeywordForm*>(furniture->GetBaseObject())) {
					for (auto name : names) if (keywords->HasKeywordString(name)) hard = true;
				}
			}
			if (hard) break;
			bool dialogue = false;
			if (auto* ui = RE::UI::GetSingleton(); ui && ui->IsMenuOpen(RE::DialogueMenu::MENU_NAME)) {
				auto* manager = RE::MenuTopicManager::GetSingleton();
				if (manager) if (auto partner = manager->speaker.get()) if (auto* eye = Eye(partner.get())) { HeadTarget = eye->world.translate; dialogue = true; }
			}
			if (!dialogue) {
				constexpr double degrees = 57.29577951308232;
				const auto h = std::abs(static_cast<double>(third->freeRotation.x) * degrees);
				const auto v = std::abs(static_cast<double>(-player->GetAngleX() + third->freeRotation.y) * degrees);
				if (h < g.hmin || h > g.hmax || v < g.vmin || v > g.vmax) break;
			}
			if (!camera->cameraRoot) break;
			if (auto* eye = Eye(player); eye && eye->world.translate.GetDistance(camera->cameraRoot->world.translate) < g.distance) { hard = true; break; }
			if (!dialogue) HeadTarget = camera->cameraRoot->world.rotate * RE::NiPoint3{ 0, 2000, 0 } + camera->cameraRoot->world.translate;
			success = true;
		} while (false);
		if (success) HeadState = (HeadState | 1) & ~4;
		else HeadState &= ~1;
		if (player) {
			player->AsActorState()->actorState2.headTracking = success ? 1u : 0u;
			if (success || hard) player->SetGraphVariableBool("IsNPC", success);
		}
	}
	void Head(Context&)
	{
		if (HeadState != 1) return;
		auto* player = RE::PlayerCharacter::GetSingleton();
		if (!player) return;
		auto* process = player->GetActorRuntimeData().currentProcess;
		auto* race = player->GetRace();
		if (process && race && race->data.flags.any(RE::RACE_DATA::Flag::kUseHeadTrackAnims)) process->SetHeadtrackTarget(player, HeadTarget);
	}
	void Gold(Context& ctx)
	{
		auto* form = reinterpret_cast<RE::TESForm*>(ctx.rbx);
		const auto value = static_cast<std::int32_t>(ctx.rax);
		if (form && form->GetFormID() >= 0xFF000000 && form->Is(RE::FormType::AlchemyItem) && value > 0) {
			ctx.rax = static_cast<std::uint32_t>(std::max(1, static_cast<std::int32_t>(static_cast<double>(value) * g.multiplier)));
		}
	}
	void Detection(Context& ctx)
	{
		auto* observer = *reinterpret_cast<RE::Actor**>(ctx.Stack() + 0x70);
		auto* target = reinterpret_cast<RE::Actor*>(ctx.rbx);
		auto* player = RE::PlayerCharacter::GetSingleton();
		auto& result = *reinterpret_cast<std::int32_t*>(ctx.rbp + 0xD0);
		result = std::max(result, -1000);
		if (!observer || !target || !player || observer == target || observer == player || target == player || observer->IsPlayerTeammate() || !target->IsPlayerTeammate()) return;
		using Detect = bool(RE::BSScript::IVirtualMachine*, std::uint32_t, RE::Actor*, RE::Actor*);
		static REL::Relocation<Detect> canDetect{ RELOCATION_ID(53894, 54706) };
		if (g.playerGate && canDetect(RE::BSScript::Internal::VirtualMachine::GetSingleton(), 0, player, observer)) return;
		bool hide = g.bleed && target->AsActorState()->IsBleedingOut();
		if (!hide && (!g.noCombat || (!target->IsInCombat() && !player->IsInCombat()))) {
			hide = g.sneak && target->IsSneaking();
			if (!hide && g.invis) {
				using Find = RE::ActiveEffect*(RE::MagicTarget*, std::uint32_t, bool);
				static REL::Relocation<Find> find{ RELOCATION_ID(33752, 34536) };
				hide = find(target->AsMagicTarget(), 11, false) != nullptr;
			}
		}
		if (hide) result = -1000;
	}
	void Training(Context& ctx) { ctx.rdx = 0; }

	struct Patch
	{
		std::uintptr_t address;
		std::vector<std::uint8_t> expected;
		Callback callback{};
		bool call{};
		Continuation chain{};
	};
	bool Install()
	{
		std::vector<Patch> patches;
		auto add = [&](REL::RelocationID id, std::ptrdiff_t se, std::ptrdiff_t ae, std::initializer_list<std::uint8_t> seBytes, std::initializer_list<std::uint8_t> aeBytes, Callback cb = nullptr, bool call = false) {
			patches.push_back({ id.address() + REL::Relocate(se, ae), REL::Module::IsAE() ? std::vector(aeBytes) : std::vector(seBytes), cb, call });
		};
		if (g.heal) {
			if (g.levelMask & 1) add(RELOCATION_ID(40560, 41567), 0x11B, 0x1B8, { 0xE8,0xA0,0xA0,0xF3,0xFF }, { 0xE8,0xE3,0x66,0xF3,0xFF });
			if (g.levelMask & 2) add(RELOCATION_ID(40560, 41567), 0x146, 0x1DF, { 0xE8,0x75,0xA0,0xF3,0xFF }, { 0xE8,0xBC,0x66,0xF3,0xFF });
			if (g.levelMask & 4) add(RELOCATION_ID(40560, 41567), 0x171, 0x206, { 0xE8,0x4A,0xA0,0xF3,0xFF }, { 0xE8,0x95,0x66,0xF3,0xFF });
		}
		if (g.training) add(RELOCATION_ID(51793, 52667), 0xB9, 0xC3, { 0xE8,0x32,0x74,0xD1,0xFF }, { 0xE8,0x78,0x96,0xD0,0xFF }, Training, true);
		if (g.potion && g.multiplier != 1.0) {
			for (auto offset : { 0x2E, 0x67, 0x95 }) add(RELOCATION_ID(14799, 14978), offset, offset == 0x95 ? 0x97 : offset, { 0x48,0x83,0xC4,0x30,0x5B }, { 0x48,0x83,0xC4,0x30,0x5B }, Gold);
		}
		if (g.detection) add(RELOCATION_ID(41659, 42742), 0x52B, 0x680, { 0x8B,0x95,0xD0,0,0,0 }, { 0x8B,0x95,0xD0,0,0,0 }, Detection);
		if (g.head) {
			const auto frame = RELOCATION_ID(35565, 36564).address() + REL::Relocate(0x1E, 0x3E);
			// Better Stealing chains its frame callback through the same call, so the callee may already be its hook.
			if (*reinterpret_cast<const std::uint8_t*>(frame) != 0xE8) logger::error("Frame site at RVA {:X} is not a call; head tracking not installed.", frame - REL::Module::get().base());
			else {
				patches.push_back({ frame, { 0xE8 }, Frame, true });
				add(RELOCATION_ID(32289, 33025), 0x4A, 0x4C, { 0x48,0x8B,0x5C,0x24,0x40 }, { 0x48,0x8B,0x7C,0x24,0x40 }, Camera);
				// PlayerCharacter vtable slot 0xAD.
				add(RELOCATION_ID(39375, 40447), 0xC26, 0x12CA, { 0xF3,0x0F,0x10,0x87,0x10,0x0A,0,0 }, { 0xF3,0x0F,0x10,0x86,0x18,0x0A,0,0 }, Head);
			}
		}
		std::uintptr_t sleepSite{};
		if (g.sleep) {
			sleepSite = RELOCATION_ID(51614, 52486).address() + REL::Relocate(0x1CE, 0x1D0);
			add(RELOCATION_ID(51614, 52486), 0x1CE, 0x1D0, { 0x0F,0x2F,0x05,0x43,0x58,0xC6,0,0x0F,0x82,0x90,1,0,0 }, { 0x0F,0x2F,0x05,0x39,0x4B,0x17,1,0x0F,0x82,0x90,1,0,0 });
		}
		for (auto& p : patches) if (std::memcmp(reinterpret_cast<const void*>(p.address), p.expected.data(), p.expected.size()) != 0) {
			if (p.callback && !p.call) p.chain = ExistingHook(p.address);
			if (!p.chain.target) {
				logger::error("Original bytes mismatch at RVA {:X}; refusing all Gameplay Tweaks patches.", p.address - REL::Module::get().base());
				return false;
			}
			logger::info("Chaining existing {} at RVA {:X} through {:X}.", p.chain.sourceCall ? "framework call" : "branch", p.address - REL::Module::get().base(), p.chain.target);
		}
		for (const auto& p : patches) {
			if (p.address == sleepSite) {
				class SleepStub : public Xbyak::CodeGenerator
				{
				public:
					explicit SleepStub(std::uintptr_t site) : CodeGenerator(256)
					{
						Xbyak::Label threshold, next, wait;
						sub(rsp, 16); movdqu(ptr[rsp], xmm1); cvtss2sd(xmm1, xmm0);
						comisd(xmm1, ptr[rip + threshold]); jp("normal"); jb("less");
						L("normal"); movdqu(xmm1, ptr[rsp]); lea(rsp, ptr[rsp + 16]); jmp(ptr[rip + next]);
						L("less"); movdqu(xmm1, ptr[rsp]); lea(rsp, ptr[rsp + 16]); jmp(ptr[rip + wait]);
						L(threshold); dq(std::bit_cast<std::uint64_t>(g.seconds));
						L(next); dq(site + 13); L(wait); dq(site + 13 + 0x190); ready();
					}
				};
				auto stub = std::make_unique<SleepStub>(p.address);
				REL::safe_fill(p.address, 0x90, p.expected.size());
				SKSE::GetTrampoline().write_branch<5>(p.address, stub->getCode()); stubs.push_back(std::move(stub));
			} else if (p.callback) {
				auto stub = std::make_unique<Stub>(p.address, p.expected.size(), p.callback, p.call, p.chain);
				if (p.call) SKSE::GetTrampoline().write_call<5>(p.address, stub->getCode());
				else {
					REL::safe_fill(p.address, 0x90, p.expected.size());
					SKSE::GetTrampoline().write_branch<5>(p.address, stub->getCode());
				}
				stubs.push_back(std::move(stub));
			} else REL::safe_fill(p.address, 0x90, p.expected.size());
		}
		logger::info("Installed {} guarded Gameplay Tweaks sites.", patches.size());
		return true;
	}
}

SKSEPluginLoad(const SKSE::LoadInterface* skse)
{
	SKSE::Init(skse, { .trampoline = true, .trampolineSize = 512 });
	return ReadSettings() && Install();
}
