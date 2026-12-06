#include <xbyak/xbyak.h>
#include "Tags.h"
#include <algorithm>
#include <atomic>
#include <bit>
#include <charconv>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <limits>
#include <map>
#include <optional>
#include <unordered_set>
#include <vector>

namespace
{
	constexpr RE::FormID permanentOwner = 0x4F828;
	struct Settings
	{
		bool enabled = true;
		bool fixCount = true;
		bool excludeEnchanted = false;
		int maxPrice = 500;
		std::string ignore, always, require;
		std::string excludes = "44E63:Skyrim.esm;44E6A:Skyrim.esm;44E67:Skyrim.esm;44E6C:Skyrim.esm;44E6E:Skyrim.esm;44E65:Skyrim.esm;19958:Skyrim.esm;19952:Skyrim.esm;60CC2:Skyrim.esm;6F266:Skyrim.esm;5598C:Skyrim.esm;19954:Skyrim.esm;1994F:Skyrim.esm";
	} settings;
	std::unordered_set<RE::FormID> excluded;
	bool requireKeywords = false;
	std::vector<RE::BGSKeyword*> ignoredKeywords, alwaysKeywords, requiredKeywords;

	std::string Trim(std::string text)
	{
		const auto first = text.find_first_not_of(" \t\r\n");
		return first == std::string::npos ? "" : text.substr(first, text.find_last_not_of(" \t\r\n") - first + 1);
	}
	std::string Lower(std::string text)
	{
		for (auto& c : text) { c = static_cast<char>(std::tolower(static_cast<unsigned char>(c))); }
		return text;
	}
	std::vector<std::string> Split(const std::string& text)
	{
		std::vector<std::string> result;
		std::size_t start = 0;
		for (;;) {
			const auto end = text.find(';', start);
			auto part = text.substr(start, end - start);
			if (!part.empty()) { result.push_back(std::move(part)); }
			if (end == std::string::npos) { return result; }
			start = end + 1;
		}
	}
	bool ParseBool(const std::string& value, bool& result)
	{
		const auto text = Lower(value);
		if (text == "true" || text == "t" || text == "1" || text == "yes" || text == "y") { result = true; return true; }
		if (text == "false" || text == "f" || text == "0" || text == "no" || text == "n") { result = false; return true; }
		return false;
	}
	bool ParseInt(std::string text, int& result)
	{
		bool negative = !text.empty() && text.front() == '-';
		if (negative) { text.erase(0, 1); }
		bool hex = text.starts_with("0x") || text.starts_with("0X");
		if (hex) { text.erase(0, 2); }
		else if (!text.empty() && (text.back() == 'h' || text.back() == 'H')) { hex = true; text.pop_back(); }
		long double number;
		if (hex) {
			std::uint32_t integer = 0;
			const auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), integer, 16);
			if (error != std::errc{} || end != text.data() + text.size()) { return false; }
			number = integer;
		} else {
			std::erase(text, ',');
			char* end = nullptr;
			number = std::strtold(text.c_str(), &end);
			if (end == text.c_str() || *end || !std::isfinite(number) || number < 0) { return false; }
		}
		if (negative) { number = -number; }
		if (number < std::numeric_limits<int>::min() || number > std::numeric_limits<int>::max()) { return false; }
		result = static_cast<int>(number);
		return true;
	}
	void LoadSettings()
	{
		std::ifstream file("Data/NetScriptFramework/Plugins/BetterStealing.config.txt");
		std::string line;
		bool firstLine = true;
		while (std::getline(file, line)) {
			if (firstLine && line.starts_with("\xEF\xBB\xBF")) { line.erase(0, 3); }
			firstLine = false;
			auto text = Trim(line);
			if (text.empty() || text.front() == '#') { continue; }
			const auto space = text.find_first_of(" \t\r\n");
			if (space == std::string::npos) { logger::warn("Invalid configuration line: {}", line); continue; }
			const auto key = Lower(text.substr(0, space));
			auto value = Trim(text.substr(space));
			if (value.empty() || value.front() != '=') { logger::warn("Invalid configuration line: {}", line); continue; }
			value = Trim(value.substr(1));
			bool valid = true;
			if (key == "enabled") { valid = ParseBool(value, settings.enabled); }
			else if (key == "fixbadstolenitemcount") { valid = ParseBool(value, settings.fixCount); }
			else if (key == "excludeenchanteditems") { valid = ParseBool(value, settings.excludeEnchanted); }
			else if (key == "maxprice") { valid = ParseInt(value, settings.maxPrice); }
			else {
				if (value.size() >= 2 && ((value.front() == '"' && value.back() == '"') || (value.front() == '\'' && value.back() == '\''))) { value = value.substr(1, value.size() - 2); }
				if (key == "ignorekeywords") { settings.ignore = value; }
				else if (key == "alwayskeywords") { settings.always = value; }
				else if (key == "requirekeywords") { settings.require = value; }
				else if (key == "excludeformids") { settings.excludes = value; }
			}
			if (!valid) { logger::warn("Invalid value for {}; retaining previous value", key); }
		}
		logger::info("Enabled={} FixBadStolenItemCount={} MaxPrice={} ExcludeEnchantedItems={}", settings.enabled, settings.fixCount, settings.maxPrice, settings.excludeEnchanted);
		logger::info("IgnoreKeywords='{}' AlwaysKeywords='{}' RequireKeywords='{}' ExcludeFormIds='{}'", settings.ignore, settings.always, settings.require, settings.excludes);
	}
	void ResolveForms()
	{
		excluded.clear();
		auto handler = RE::TESDataHandler::GetSingleton();
		for (const auto& pair : Split(settings.excludes)) {
			const auto colon = pair.find(':');
			std::uint32_t id = 0;
			if (colon == std::string::npos || colon == 0 || colon + 1 == pair.size()) { excluded.clear(); logger::error("Invalid ExcludeFormIds entry '{}'; exclusion list disabled", pair); break; }
			const auto [end, error] = std::from_chars(pair.data(), pair.data() + colon, id, 16);
			if (error != std::errc{} || end != pair.data() + colon || (id & 0xFF000000)) { excluded.clear(); logger::error("Invalid ExcludeFormIds entry '{}'; exclusion list disabled", pair); break; }
			if (auto form = handler->LookupForm(id, pair.substr(colon + 1))) { excluded.insert(form->GetFormID()); }
			else { logger::warn("Missing excluded form '{}'", pair); }
		}
		auto resolve = [&](const std::string& text, std::vector<RE::BGSKeyword*>& output) {
			output.clear();
			for (const auto& name : Split(text)) {
				for (auto keyword : handler->GetFormArray<RE::BGSKeyword>()) {
					if (keyword && Lower(keyword->formEditorID.c_str()) == Lower(name)) { output.push_back(keyword); }
				}
			}
		};
		resolve(settings.ignore, ignoredKeywords); resolve(settings.always, alwaysKeywords); resolve(settings.require, requiredKeywords);
		requireKeywords = !Split(settings.require).empty();
		logger::info("Resolved {} excluded forms", excluded.size());
	}

	std::uint32_t Tag(RE::ExtraDataList* data)
	{
		static REL::Relocation<float(RE::ExtraDataList*)> get{ RELOCATION_ID(11773, 11919) };
		const auto value = get(data);
		return StealingTags::Read(value);
	}
	void SetTag(RE::ExtraDataList* data, std::uint32_t value)
	{
		static REL::Relocation<void(RE::ExtraDataList*, float)> set{ RELOCATION_ID(11774, 11920) };
		set(data, std::bit_cast<float>(value));
	}
	bool Permanent(RE::ExtraDataList* data)
	{
		auto owner = data ? data->GetOwner() : nullptr;
		return owner && owner->GetFormID() == permanentOwner;
	}
	enum class Type { unknown, take, harvest, container, pickpocket };
	struct Theft
	{
		Type type = Type::unknown;
		RE::Actor* thief = nullptr;
		RE::NiPointer<RE::TESObjectREFR> reference;
		RE::TESForm* object = nullptr;
		RE::TESForm* owner = nullptr;
		int count = 0;
		bool detected = false;
		bool finished = false;
	};
	struct Transfer { RE::TESForm* object; RE::TESForm* owner; int count; std::uint32_t tag; };
	std::recursive_mutex mutex;
	// Pending NiPointers must not release engine references during CRT shutdown.
	auto& thefts = *new std::map<DWORD, std::vector<Theft>>;
	std::optional<std::vector<Transfer>> transfers;
	std::uint32_t tagCounter = 0;
	int applyFrames = -1, pickpocketFrames = -1, cleanupFrames = -1;
	std::atomic_bool loading = false;

	void ResetPending()
	{
		std::map<DWORD, std::vector<Theft>> discarded;
		{
			std::scoped_lock lock(mutex);
			discarded.swap(thefts);
			transfers.reset();
			applyFrames = pickpocketFrames = cleanupFrames = -1;
		}
		logger::info("Cleared pending theft state at game boundary ({} thread queues)", discarded.size());
	}

	struct MainMenu final : RE::BSTEventSink<RE::MenuOpenCloseEvent>
	{
		RE::BSEventNotifyControl ProcessEvent(const RE::MenuOpenCloseEvent* event, RE::BSTEventSource<RE::MenuOpenCloseEvent>*) override
		{
			if (event && event->opening && event->menuName == RE::MainMenu::MENU_NAME) { ResetPending(); }
			return RE::BSEventNotifyControl::kContinue;
		}
	};

	RE::NiPointer<RE::TESObjectREFR> ContainerTarget()
	{
		return RE::TESObjectREFR::LookupByHandle(RE::ContainerMenu::GetTargetRefHandle());
	}
	RE::NiPointer<RE::TESObjectREFR> PickpocketTarget()
	{
		if (RE::ContainerMenu::GetContainerMode() != RE::ContainerMenu::ContainerMode::kPickpocket) { return nullptr; }
		auto target = ContainerTarget();
		if (!target || !target->As<RE::Actor>()) { return nullptr; }
		return target;
	}
	bool Conditions(RE::InventoryEntryData* entry, RE::ExtraDataList* data)
	{
		auto object = entry->object;
		if (object->GetFormID() == 0xF || excluded.contains(object->GetFormID()) || (settings.excludeEnchanted && data->HasType<RE::ExtraEnchantment>())) { return false; }
		auto keywordForm = skyrim_cast<RE::BGSKeywordForm*>(object);
		auto has = [&](const auto& keywords) { return keywordForm && std::ranges::any_of(keywords, [&](auto keyword) { return keywordForm->HasKeyword(keyword); }); };
		if (has(ignoredKeywords)) { return false; }
		if (has(alwaysKeywords)) { return true; }
		if (requireKeywords && !has(requiredKeywords)) { return false; }
		return settings.maxPrice <= 0 || entry->GetValue() <= settings.maxPrice;
	}
	void Cleanup(RE::InventoryChanges* inventory)
	{
		if (!inventory || !inventory->entryList) { return; }
		for (auto entry : *inventory->entryList) {
			if (!entry || !entry->extraLists) { continue; }
			for (auto data : *entry->extraLists) {
				if (data) { const auto tag = Tag(data); if (tag && !(tag & 0x80000000U)) { SetTag(data, 0); } }
			}
		}
	}
	void ProcessInventory(const Theft& theft, RE::TESForm* object, int count, RE::TESObjectREFR* instance, std::optional<std::uint32_t> tag = {})
	{
		auto inventory = theft.thief->GetInventoryChanges();
		if (!inventory || !inventory->entryList || !object || (instance && Permanent(&instance->extraList))) { return; }
		for (auto entry : *inventory->entryList) {
			if (!entry || entry->object != object) { continue; }
			RE::ExtraDataList* best = nullptr;
			int bestCount = 0;
			if (entry->extraLists) {
				for (auto data : *entry->extraLists) {
					if (!data) { continue; }
					const int size = static_cast<std::uint16_t>(data->GetCount());
					if (size > 0 && data->GetOwner() && (!tag || Tag(data) == *tag) && !Permanent(data) && Conditions(entry, data) && (!best || std::abs(static_cast<std::int64_t>(count) - bestCount) > std::abs(static_cast<std::int64_t>(count) - size))) { best = data; bestCount = size; }
				}
			}
			if (best) {
				if (!theft.detected) { best->SetOwner(nullptr); }
				else if (auto owner = RE::TESForm::LookupByID(permanentOwner)) { best->SetOwner(owner); }
			}
			break;
		}
	}
	void Process(const Theft& theft)
	{
		if (theft.thief != RE::PlayerCharacter::GetSingleton()) { return; }
		if (theft.type == Type::take || theft.type == Type::harvest) {
			if (theft.object && theft.count > 0 && theft.owner) { ProcessInventory(theft, theft.object, theft.count, theft.type == Type::take ? theft.reference.get() : nullptr); }
		} else if (theft.type == Type::container || theft.type == Type::pickpocket) {
			std::optional<std::vector<Transfer>> pending;
			{ std::scoped_lock lock(mutex); pending.swap(transfers); }
			if (pending) { for (const auto& transfer : *pending) { ProcessInventory(theft, transfer.object, transfer.count, nullptr, transfer.tag); } }
			Cleanup(theft.thief->GetInventoryChanges());
		}
	}
	Theft& Begin()
	{
		auto& records = thefts[GetCurrentThreadId()];
		if (records.empty() || records.back().finished) { records.emplace_back(); }
		return records.back();
	}
	Type CallerType(std::uintptr_t address)
	{
		struct Range { REL::RelocationID id; std::size_t seSize, aeSize; Type type; };
		static const Range ranges[]{
			{ RELOCATION_ID(50196, 51125), 0x18C, 0x198, Type::container },
			{ RELOCATION_ID(39456, 40533), 0x647, 0x647, Type::take },
			{ RELOCATION_ID(36521, 37521), 0x52F, 0x534, Type::take },
			{ RELOCATION_ID(14692, 14864), 0x42E, 0x553, Type::harvest }
		};
		for (const auto& range : ranges) { const auto start = range.id.address(); if (address >= start && address < start + REL::Relocate(range.seSize, range.aeSize)) { return range.type; } }
		return Type::unknown;
	}
	struct Registers
	{
		std::uintptr_t r11, r10, r9, r8, dx, cx, ax, flags;
		std::uintptr_t Stack() const { return reinterpret_cast<std::uintptr_t>(this) + sizeof(Registers); }
	};
	void AlarmBegin(Registers* registers)
	{
		if (loading) { return; }
		RE::NiPointer<RE::TESObjectREFR> reference{ reinterpret_cast<RE::TESObjectREFR*>(registers->dx) };
		std::scoped_lock lock(mutex);
		if (loading) { return; }
		auto& theft = Begin();
		theft.type = CallerType(*reinterpret_cast<std::uintptr_t*>(registers->Stack()));
		theft.thief = reinterpret_cast<RE::Actor*>(registers->cx);
		std::swap(theft.reference, reference);
		theft.object = reinterpret_cast<RE::TESForm*>(registers->r8);
		theft.count = static_cast<int>(registers->r9);
		theft.owner = *reinterpret_cast<RE::TESForm**>(registers->Stack() + 48);
	}
	void AlarmEnd(Registers* registers)
	{
		std::scoped_lock lock(mutex);
		if (loading) { return; }
		auto found = thefts.find(GetCurrentThreadId());
		if (found == thefts.end() || found->second.empty() || found->second.back().finished) { return; }
		auto& theft = found->second.back();
		theft.detected = *reinterpret_cast<std::uint8_t*>(registers->Stack() + 64) != 0;
		theft.finished = true; applyFrames = 1;
	}
	void OpenContainer(Registers*)
	{
		if (loading) { return; }
		auto target = PickpocketTarget();
		std::scoped_lock lock(mutex);
		if (loading) { return; }
		transfers.emplace(); cleanupFrames = 3;
		if (target) {
			auto& theft = Begin(); theft.type = Type::pickpocket; theft.thief = RE::PlayerCharacter::GetSingleton();
			theft.owner = target->GetBaseObject(); std::swap(theft.reference, target); theft.object = nullptr; theft.count = 0; theft.detected = false;
			theft.finished = true; pickpocketFrames = 3;
		}
	}
	void TransferItem(Registers* registers, bool returning)
	{
		if (loading) { return; }
		auto target = PickpocketTarget();
		if (!target && RE::ContainerMenu::GetContainerMode() == RE::ContainerMenu::ContainerMode::kSteal) { target = ContainerTarget(); }
		auto player = RE::PlayerCharacter::GetSingleton();
		auto destination = reinterpret_cast<RE::TESObjectREFR*>(registers->cx);
		auto source = *reinterpret_cast<RE::TESObjectREFR**>(registers->Stack() + 40);
		if (!target || (returning ? destination != target.get() || source != player : destination != player || source != target.get())) { return; }
		auto object = reinterpret_cast<RE::TESForm*>(registers->dx);
		auto data = reinterpret_cast<RE::ExtraDataList*>(registers->r8);
		int count = static_cast<int>(registers->r9);
		if (!object || !data || count <= 0) { return; }
		auto owner = data->GetOwner(); auto tag = Tag(data);
		if (!owner || (tag & 0x80000000U) || owner->GetFormID() == permanentOwner) { return; }
		if (!returning) {
			{ std::scoped_lock lock(mutex); if (loading || !transfers) { return; } tagCounter = tag = StealingTags::Next(tagCounter); }
			SetTag(data, tag);
			std::scoped_lock lock(mutex);
			if (!loading && transfers) { transfers->push_back({ object, owner, count, tag }); }
		} else {
			if (tag) { SetTag(data, 0); }
			std::scoped_lock lock(mutex);
			if (loading || !transfers) { return; }
			for (std::size_t index = transfers->size(); index > 0 && count > 0;) {
				--index; auto& item = (*transfers)[index];
				if (item.object == object && item.owner == owner && item.tag == tag) {
					if (count >= item.count) { count -= item.count; transfers->erase(transfers->begin() + static_cast<std::ptrdiff_t>(index)); }
					else { item.count -= count; count = 0; }
				}
			}
		}
	}
	void AddActor(Registers* registers) { TransferItem(registers, false); }
	void AddObject(Registers* registers) { TransferItem(registers, true); }
	bool Due(int& frames, bool condition)
	{
		if (frames < 0 || !condition) { return false; }
		if (frames > 0) { --frames; return false; }
		frames = -1; return true;
	}
	void Frame(Registers*)
	{
		if (loading) { return; }
		const bool pickpocketing = PickpocketTarget() != nullptr;
		const bool containerOpen = RE::ContainerMenu::GetTargetRefHandle() != 0;
		auto main = RE::Main::GetSingleton(); auto ui = RE::UI::GetSingleton();
		static REL::Relocation<std::uint8_t*> paused{ RELOCATION_ID(516935, 403437) };
		const bool unpaused = main && !main->GetRuntimeData().freezeTime && !*paused && ui && !ui->GameIsPaused();
		std::vector<Theft> finished;
		bool cleanup = false;
		{
			std::scoped_lock lock(mutex);
			if (loading) { return; }
			if (Due(pickpocketFrames, !pickpocketing)) { applyFrames = 0; }
			if (Due(applyFrames, unpaused)) {
				for (auto it = thefts.begin(); it != thefts.end();) {
					auto& records = it->second;
					for (std::size_t index = records.size(); index > 0;) { --index; if (records[index].finished) { finished.push_back(std::move(records[index])); records.erase(records.begin() + static_cast<std::ptrdiff_t>(index)); } }
					if (records.empty()) { it = thefts.erase(it); } else { ++it; }
				}
			}
			cleanup = Due(cleanupFrames, unpaused && !containerOpen && applyFrames < 0 && pickpocketFrames < 0);
		}
		for (const auto& theft : finished) { Process(theft); }
		if (cleanup) { if (auto player = RE::PlayerCharacter::GetSingleton()) { Cleanup(player->GetInventoryChanges()); } }
	}

	struct Hook
	{
		const char* name; REL::RelocationID id; std::ptrdiff_t seOffset, aeOffset;
		std::vector<std::uint8_t> seBytes, aeBytes; void (*callback)(Registers*);
	};
	class Stub : public Xbyak::CodeGenerator
	{
	public:
		Stub(std::uintptr_t address, const std::vector<std::uint8_t>& bytes, void (*callback)(Registers*))
		{
			pushfq(); push(rax); push(rcx); push(rdx); push(r8); push(r9); push(r10); push(r11); push(rbx);
			mov(rbx, rsp); sub(rsp, 0x80); and_(rsp, static_cast<std::uint32_t>(-16));
			for (int index = 0; index < 6; ++index) { movdqu(ptr[rsp + 0x20 + 16 * index], Xbyak::Xmm(index)); }
			lea(rcx, ptr[rbx + 8]); mov(rax, reinterpret_cast<std::uintptr_t>(callback)); call(rax);
			for (int index = 0; index < 6; ++index) { movdqu(Xbyak::Xmm(index), ptr[rsp + 0x20 + 16 * index]); }
			mov(rsp, rbx); pop(rbx); pop(r11); pop(r10); pop(r9); pop(r8); pop(rdx); pop(rcx); pop(rax); popfq();
			const bool callSite = bytes.front() == 0xE8;
			// A call site is rewritten as a call, so jumping to its current callee returns to the site and keeps a hook already there chained.
			if (!callSite) { db(bytes.data(), bytes.size()); }
			jmp(ptr[rip]); dq(callSite ? address + 5 + *reinterpret_cast<const std::int32_t*>(address + 1) : address + bytes.size()); ready();
		}
	};
	bool Install()
	{
		const std::vector<Hook> hooks{
			{ "steal alarm entry", RELOCATION_ID(36427, 37422), 0, 0, {0x48,0x8B,0xC4,0x44,0x89,0x48,0x20}, {0x48,0x8B,0xC4,0x44,0x89,0x48,0x20}, AlarmBegin },
			{ "steal alarm result", RELOCATION_ID(36427, 37422), 0x9D3, 0x9E6, {0x48,0x81,0xC4,0x38,0x01,0,0}, {0x48,0x81,0xC4,0x38,0x01,0,0}, AlarmEnd },
			{ "container opening", RELOCATION_ID(50195, 51124), 0x20, 0x20, {0xE8,0x6B,0x0C,0x67,0}, {0xE8,0x2B,0x50,0x6B,0}, OpenContainer },
			{ "actor transfer", RELOCATION_ID(36525, 37525), 0, 0, {0x44,0x89,0x4C,0x24,0x20}, {0x44,0x89,0x4C,0x24,0x20}, AddActor },
			{ "object transfer", RELOCATION_ID(19282, 19708), 0, 0, {0x40,0x55,0x56,0x57,0x41,0x54}, {0x40,0x55,0x56,0x57,0x41,0x54}, AddObject }
		};
		const auto frame = RELOCATION_ID(35565, 36564).address() + REL::Relocate(0x1E, 0x3E);
		auto verify = [](std::uintptr_t address, const auto& bytes) { return std::equal(bytes.begin(), bytes.end(), reinterpret_cast<const std::uint8_t*>(address)); };
		const auto countAddress = REL::RelocationID(15821, 16059).address() + REL::Relocate(0x110A, 0xFAE);
		const std::vector<std::uint8_t> countOriginal = REL::Module::IsAE() ? std::vector<std::uint8_t>{0x0F,0xB7,0x95,0xB0,0x01,0,0} : std::vector<std::uint8_t>{0x0F,0xB7,0x95,0xA0,0x01,0,0};
		const bool fixCount = settings.fixCount && verify(countAddress, countOriginal);
		if (settings.fixCount && !fixCount) { logger::error("Stolen count patch bytes mismatch; skipping the stolen count repair"); }
		if (settings.enabled) {
			for (const auto& hook : hooks) {
				const auto address = hook.id.address() + REL::Relocate(hook.seOffset, hook.aeOffset);
				if (!verify(address, REL::Module::IsAE() ? hook.aeBytes : hook.seBytes)) { logger::error("{} bytes mismatch; refusing installation", hook.name); return false; }
			}
			// GamePlayTweaks chains its frame callback through the same call, so the callee may already be its hook.
			if (*reinterpret_cast<const std::uint8_t*>(frame) != 0xE8) { logger::error("framework frame is not a call; refusing installation"); return false; }
			auto install = [](std::uintptr_t address, const std::vector<std::uint8_t>& bytes, void (*callback)(Registers*)) {
				Stub stub(address, bytes, callback);
				const auto code = reinterpret_cast<std::uintptr_t>(SKSE::GetTrampoline().allocate(stub.getSize())); std::memcpy(reinterpret_cast<void*>(code), stub.getCode(), stub.getSize());
				if (bytes.front() == 0xE8) { SKSE::GetTrampoline().write_call<5>(address, code); return; }
				SKSE::GetTrampoline().write_branch<5>(address, code);
				if (bytes.size() > 5) { REL::safe_fill(address + 5, 0x90, bytes.size() - 5); }
			};
			for (const auto& hook : hooks) { install(hook.id.address() + REL::Relocate(hook.seOffset, hook.aeOffset), REL::Module::IsAE() ? hook.aeBytes : hook.seBytes, hook.callback); }
			install(frame, { 0xE8 }, Frame);
		}
		if (fixCount) {
			// On AE the full transfer count is in r12d; the stack slot SE reads has been cleared by then.
			const std::uint8_t se[]{0x8B,0x54,0x24,0x60,0x90,0x90,0x90};
			const std::uint8_t ae[]{0x41,0x8B,0xD4,0x90,0x90,0x90,0x90};
			REL::safe_write(countAddress, REL::Module::IsAE() ? ae : se, sizeof(se));
		}
		logger::info("Better Stealing installed"); return true;
	}
}

SKSEPluginLoad(const SKSE::LoadInterface* skse)
{
	SKSE::Init(skse, { .trampoline = true, .trampolineSize = 4096 });
	LoadSettings();
	if (!Install()) { return false; }
	if (settings.enabled) {
		SKSE::GetMessagingInterface()->RegisterListener([](SKSE::MessagingInterface::Message* message) {
			switch (message->type) {
			case SKSE::MessagingInterface::kDataLoaded:
				ResolveForms();
				if (auto ui = RE::UI::GetSingleton()) { static MainMenu menu; ui->AddEventSink(&menu); }
				break;
			case SKSE::MessagingInterface::kPreLoadGame:
				loading = true;
				ResetPending();
				break;
			case SKSE::MessagingInterface::kPostLoadGame:
				ResetPending();
				if (auto player = RE::PlayerCharacter::GetSingleton()) { Cleanup(player->GetInventoryChanges()); }
				loading = false;
				break;
			case SKSE::MessagingInterface::kNewGame:
				ResetPending();
				loading = false;
				break;
			}
		});
	}
	return true;
}
