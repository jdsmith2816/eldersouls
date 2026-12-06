#include "main.h"
#include "config_path.h"

#include <iomanip>
#include <iostream>

namespace
{
	template <class T>
	void Array(const std::vector<T>& values)
	{
		std::cout << '[';
		bool first = true;
		for (const auto& value : values) {
			if (!first) {
				std::cout << ',';
			}
			first = false;
			if constexpr (std::is_same_v<T, std::string>) {
				std::cout << std::quoted(value);
			} else {
				std::cout << value;
			}
		}
		std::cout << ']';
	}

	void Dump(const char* kind, const INIData& entry)
	{
		const auto& [form, strings, filters, levels, gender, count, chance] = entry;
		std::cout << '[' << std::quoted(kind) << ',';
		if (const auto id = std::get_if<FormIDPair>(&form)) {
			std::cout << '[' << id->first << ',' << std::quoted(id->second) << ']';
		} else {
			std::cout << std::quoted(std::get<std::string>(form));
		}
		std::cout << ",[";
		Array(strings.first);
		std::cout << ',';
		Array(strings.second);
		std::cout << "],[";
		Array(filters.first);
		std::cout << ',';
		Array(filters.second);
		std::cout << "],[" << levels.first.first << ',' << levels.first.second << ','
		          << levels.second.first << ',' << static_cast<unsigned>(levels.second.second.first) << ','
		          << static_cast<unsigned>(levels.second.second.second) << "],"
		          << static_cast<std::int32_t>(gender) << ',' << count << ','
		          << std::setprecision(std::numeric_limits<float>::max_digits10) << chance << "]\n";
	}
}

int main(int argc, char** argv)
{
	spdlog::set_level(spdlog::level::off);
	const auto below = std::nextafter(100.0f, 0.0f);
	const auto above = std::nextafter(100.0f, 200.0f);
	if (SPID::ChanceRequiresRoll(100.0f) || SPID::ChanceRequiresRoll(below) ||
	    SPID::ChanceRequiresRoll(above) || !SPID::ChanceRequiresRoll(99.0f) ||
	    !SPID::ChanceRequiresRoll(0.0f) || SPID::ChanceFromWord(0) != 0.0f ||
	    SPID::ChanceFromWord(0x80000000) != 50.0f ||
	    SPID::ChanceFromWord(0xFFFFFFFF) != 100.0f) {
		std::cerr << "Chance boundary check failed" << '\n';
		return 2;
	}
	if (!SPID::IsDistributionConfig(L"Data/Test_DISTR.ini") ||
	    !SPID::IsDistributionConfig(L"Data\\Test_DISTR_extra.ini") ||
	    !SPID::IsDistributionConfig(std::filesystem::absolute(L"Parent_DISTR\\Data\\Test_DISTR.ini")) ||
	    SPID::IsDistributionConfig(std::filesystem::absolute(L"Parent_DISTR\\Data\\ordinary.ini")) ||
	    SPID::IsDistributionConfig(L"Parent_DISTR/Data/ordinary.ini") ||
	    SPID::IsDistributionConfig(L"Data/Test_DISTR.INI") ||
	    SPID::IsDistributionConfig(L"Data/Test_distr.ini") ||
	    SPID::IsDistributionConfig(L"Data/Test_DISTR.txt")) {
		std::cerr << "Distribution filename check failed" << '\n';
		return 2;
	}
	for (int i = 1; i < argc; ++i) {
		CSimpleIniA ini;
		ini.SetUnicode();
		ini.SetMultiKey();
		if (ini.LoadFile(argv[i]) < 0) {
			std::cerr << "Cannot load " << argv[i] << '\n';
			return 1;
		}
		for (const auto kind : { "Spell", "Perk", "Item", "Shout", "LevSpell", "Package", "Outfit", "Keyword", "DeathItem" }) {
			INIDataVec entries;
			GetDataFromINI(ini, kind, entries);
			for (const auto& entry : entries) {
				Dump(kind, entry);
			}
		}
	}
	return 0;
}
