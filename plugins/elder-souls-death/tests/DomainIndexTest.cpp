#include "DomainIndex.h"
#include "PackLoader.h"

#include <chrono>
#include <cstdio>
#include <filesystem>
#include <map>
#include <string>
#include <string_view>
#include <utility>

namespace
{
	int failures = 0;
	const PackLoader::Tables* tables = nullptr;

	void Expect(bool ok, const std::string& what)
	{
		if (!ok) {
			++failures;
			std::fprintf(stderr, "FAIL %s\n", what.c_str());
		}
	}

	// Stands in for the load order: every plugin:local pair gets its own runtime FormID, as LookupForm gives in game.
	std::uint32_t Id(std::string_view plugin, std::uint32_t local)
	{
		static std::map<std::pair<std::string, std::uint32_t>, std::uint32_t> ids;
		return ids.try_emplace({ std::string(plugin), local }, static_cast<std::uint32_t>(ids.size() + 1)).first->second;
	}

	std::string Key(std::int32_t domain)
	{
		if (!tables || domain < 0 || static_cast<std::size_t>(domain) >= tables->keys.size()) return "?";
		const auto& key = tables->keys[static_cast<std::size_t>(domain)];
		return key.empty() ? "?" : key;
	}

	std::string Name(const PackLoader::DomainForm& entry)
	{
		char local[16];
		std::snprintf(local, sizeof(local), "%06X", entry.form.local);
		return Key(entry.domain) + " " + entry.form.plugin + ":" + local;
	}

	std::string Keys(const std::vector<std::int32_t>& domains)
	{
		std::string text = "[";
		for (const auto domain : domains) text += std::string(text.size() > 1 ? ", " : "") + Key(domain);
		return text + "]";
	}

	DomainIndex Build()
	{
		DomainIndex index;
		for (const auto& entry : tables->forms) index.Add(entry.domain, Id(entry.form.plugin, entry.form.local));
		return index;
	}

	// The filter must pass exactly the places the lookup puts in a domain.
	void ExpectAgreement(const DomainIndex& index, const DomainPlace& place, const std::string& what)
	{
		Expect(index.Contains(place) == !index.At(place).empty(), what + ": door filter and DomainsAt disagree");
	}

	void EveryGeneratedEntry(const DomainIndex& index)
	{
		std::map<std::int32_t, std::size_t> rank;
		for (const auto& entry : tables->forms) rank.try_emplace(entry.domain, rank.size());
		for (const auto& entry : tables->forms) {
			const auto form = Id(entry.form.plugin, entry.form.local);
			DomainPlace place;
			if (entry.kind == PackLoader::FormKind::Cell) place.cell = form;
			else if (entry.kind == PackLoader::FormKind::World) place.world = form;
			// A location entry matches a place whose own location is a child of it.
			else place.locations = { Id("test child of", form), form };
			const auto found = index.At(place);
			Expect(std::ranges::find(found, entry.domain) != found.end(), Name(entry) + ": DomainsAt " + Keys(found) + " misses its domain");
			Expect(index.Contains(place), Name(entry) + ": door filter would skip the Papyrus query");
			ExpectAgreement(index, place, Name(entry));
			for (std::size_t i = 1; i < found.size(); ++i) {
				Expect(rank[found[i - 1]] < rank[found[i]], Name(entry) + ": DomainsAt " + Keys(found) + " is out of priority order");
			}
		}
		Expect(rank.size() == tables->keys.size(), "every domain key has a generated form");
	}

	DomainPlace Place(std::uint32_t cell, std::uint32_t world, std::vector<std::uint32_t> locations)
	{
		return { cell, world, std::move(locations) };
	}

	void Representative(const DomainIndex& index)
	{
		const auto vigilant = [](std::uint32_t local) { return Id("Vigilant.esm", local); };
		const auto skyrim = [](std::uint32_t local) { return Id("Skyrim.esm", local); };
		struct Case { const char* name; DomainPlace place; std::vector<std::string_view> expected; };
		const Case cases[]{
			// zCHMolagWorld exterior, location zzzCHWorColdharbour.
			{ "Coldharbour exterior", Place(0, vigilant(0x06D275), { vigilant(0x06D7EA) }), { "vigilant-coldharbour" } },
			// zzzCHCharnelDulsa, an interior whose location chain reaches zzzCHWorColdharbour.
			{ "Coldharbour interior (St. Dulsa's Charnel)", Place(vigilant(0x04C45B), 0, { vigilant(0x26C05B), vigilant(0x385D9B), vigilant(0x06D7EA) }), { "vigilant-coldharbour" } },
			// zzzCHMemoryPrison sits inside Coldharbour's location chain: the memory domain comes first.
			{ "Coldharbour memory (zzzCHMemoryPrison)", Place(vigilant(0x12BE8C), 0, { vigilant(0x383676), vigilant(0x26C06B), vigilant(0x06D7EA) }), { "zzzchmemoryquest01", "vigilant-coldharbour" } },
			// A world (zCHWasteland) that two domains list.
			{ "Shared world zCHWasteland", Place(0, vigilant(0x06C8A8), {}), { "zzzchmemoryquest07", "vigilant-segment-06c8a8" } },
			{ "Apocrypha", Place(0, Id("Dragonborn.esm", 0x01C0B2), { Id("Dragonborn.esm", 0x016E2B) }), { "apocrypha" } },
			{ "Soul Cairn", Place(0, Id("Dawnguard.esm", 0x001408), { Id("Dawnguard.esm", 0x003B8F) }), { "soul-cairn" } },
			// tosArena02Riften, The Ratway Pits.
			{ "Pit arena", Place(Id("quest_pitfighter.esp", 0x00130A), 0, { Id("quest_pitfighter.esp", 0x00A4E9) }), { "pit-fighter-arenas" } },
			// EmbershardMine01, EmbershardLocation, FalkreathHoldLocation, TamrielLocation.
			{ "Ordinary dungeon (Embershard Mine)", Place(skyrim(0x0B6BE6), 0, { skyrim(0x0B712C), skyrim(0x01676F), skyrim(0x0130FF) }), {} },
			// WhiterunExterior01 in Tamriel, WhiterunLocation, WhiterunHoldLocation, TamrielLocation.
			{ "Open world (Whiterun)", Place(skyrim(0x00961B), skyrim(0x00003C), { skyrim(0x018A56), skyrim(0x016772), skyrim(0x0130FF) }), {} },
			{ "No place", Place(0, 0, {}), {} },
		};
		for (const auto& test : cases) {
			const auto found = index.At(test.place);
			std::vector<std::string_view> keys;
			for (const auto domain : found) keys.emplace_back(tables->keys[static_cast<std::size_t>(domain)]);
			Expect(keys == test.expected, std::string(test.name) + ": DomainsAt " + Keys(found));
			Expect(index.Contains(test.place) == !test.expected.empty(), std::string(test.name) + ": door filter");
			ExpectAgreement(index, test.place, test.name);
		}
	}

	void StageConfirmPacks()
	{
		const auto stamp = std::chrono::steady_clock::now().time_since_epoch().count();
		const auto directory = std::filesystem::temp_directory_path() / ("esd-stage-confirms-" + std::to_string(stamp));
		std::filesystem::create_directory(directory);
		const auto path = directory / "stage.json";
		const auto write = [&](std::string_view rows) {
			std::ofstream stream(path);
			stream << R"({"schema":1,"id":"test","requires":["Test.esp"],"domains":[],"gates":[],"flag_allowlist":[],"stage_confirms":)"
				<< rows << "}";
		};
		write(R"([{"quest":"Test.esp:000123","stage":40,"destination":"Test.esp:000456"}])");
		const auto missing = PackLoader::Load(directory, [](const std::string&) { return false; });
		Expect(missing.stageConfirms.empty(), "A missing required plugin skips its stage confirms");
		const auto present = PackLoader::Load(directory, [](const std::string&) { return true; });
		Expect(present.notices.empty() && present.stageConfirms.size() == 1, "A loaded pack supplies its stage confirm");
		if (!present.stageConfirms.empty()) {
			const auto& row = present.stageConfirms[0];
			Expect(row.trigger.plugin.empty() && row.quest.local == 0x123 && row.stage == 40 && row.destination.local == 0x456,
				"A quest-only stage confirm keeps its wildcard trigger and target");
		}
		write(R"([{"trigger":"Test.esp:000789","quest":"Test.esp:000123","stage":40,"destination":"Test.esp:000456"}])");
		const auto exact = PackLoader::Load(directory, [](const std::string&) { return true; });
		Expect(exact.stageConfirms.size() == 1 && exact.stageConfirms[0].trigger.local == 0x789, "An exact trigger is preserved");
		for (const auto stage : { "-1", "65536", "\"40\"" }) {
			write(std::string(R"([{"quest":"Test.esp:000123","stage":)") + stage + R"(,"destination":"Test.esp:000456"}])");
			const auto invalid = PackLoader::Load(directory, [](const std::string&) { return true; });
			Expect(invalid.stageConfirms.empty() && !invalid.notices.empty(), "Invalid stage rejects the pack");
		}
		for (const auto form : { "Test.esp:000123xyz", "Test.esp:0x000123" }) {
			write(std::string(R"([{"quest":")") + form + R"(","stage":40,"destination":"Test.esp:000456"}])");
			const auto invalid = PackLoader::Load(directory, [](const std::string&) { return true; });
			Expect(invalid.stageConfirms.empty() && !invalid.notices.empty(), "A form reference must contain only local hex digits");
		}
		std::filesystem::remove_all(directory);
	}
}

int main()
{
	const auto directory = std::filesystem::path(__FILE__).parent_path().parent_path() / "packs";
	const auto loaded = PackLoader::Load(directory, [](const std::string&) { return true; });
	for (const auto& notice : loaded.notices) std::fprintf(stderr, "%s\n", notice.text.c_str());
	if (!loaded.notices.empty() || loaded.forms.empty()) return 1;
	tables = &loaded;
	const auto index = Build();
	EveryGeneratedEntry(index);
	Representative(index);
	StageConfirmPacks();
	Expect(loaded.stageConfirms.size() == 6, "All six outside-domain stage confirms are in generated packs");
	if (failures) {
		std::fprintf(stderr, "%d realm domain index checks failed\n", failures);
		return 1;
	}
	std::printf("Realm domain index: %zu generated entries, %zu forms, door filter and DomainsAt agree\n",
		loaded.forms.size(), index.Size());
	return 0;
}
