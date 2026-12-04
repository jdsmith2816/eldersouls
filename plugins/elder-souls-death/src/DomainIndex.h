#pragma once

#include <algorithm>
#include <bitset>
#include <cstdint>
#include <unordered_map>
#include <vector>

struct FormSpec { const char* plugin{}; std::uint32_t local{}; };
enum class DomainFormKind : std::uint8_t { Cell, World, Location };
struct DomainForm { std::int32_t domain; DomainFormKind kind; FormSpec form; };

// The runtime forms that place a reference: its cell, its world, and its location followed by every parent.
struct DomainPlace
{
	std::uint32_t cell{};
	std::uint32_t world{};
	std::vector<std::uint32_t> locations;
};

// Realm domains keyed by the runtime FormID of each generated cell, world and location. The door filter and
// ESDeathNative.DomainsAt both read this one index.
class DomainIndex
{
public:
	// Add in RealmDomains.h order: a domain's first entry fixes its priority.
	void Add(std::int32_t domain, std::uint32_t form)
	{
		const auto rank = static_cast<std::size_t>(std::ranges::find(byRank, domain) - byRank.begin());
		if (rank == byRank.size()) byRank.push_back(domain);
		masks[form].set(rank);
	}

	std::size_t Size() const { return masks.size(); }

	// Door filter: whether any of the place's forms belongs to a domain.
	bool Contains(const DomainPlace& place) const
	{
		return masks.contains(place.cell) || masks.contains(place.world) ||
			std::ranges::any_of(place.locations, [this](std::uint32_t location) { return masks.contains(location); });
	}

	// Every domain that contains the place, highest priority first, each once.
	std::vector<std::int32_t> At(const DomainPlace& place) const
	{
		Mask found;
		const auto collect = [&](std::uint32_t form) {
			if (const auto hit = masks.find(form); hit != masks.end()) found |= hit->second;
		};
		collect(place.cell);
		collect(place.world);
		for (const auto location : place.locations) collect(location);
		std::vector<std::int32_t> domains;
		for (std::size_t rank = 0; rank < byRank.size(); ++rank) {
			if (found.test(rank)) domains.push_back(byRank[rank]);
		}
		return domains;
	}

private:
	using Mask = std::bitset<128>;
	std::unordered_map<std::uint32_t, Mask> masks;
	std::vector<std::int32_t> byRank;
};
