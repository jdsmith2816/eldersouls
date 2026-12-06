#pragma once

#include <filesystem>
#include <string>

namespace SPID
{
	inline bool IsDistributionConfig(const std::filesystem::path& path)
	{
		return path.extension() == L".ini" && path.filename().native().find(L"_DISTR") != std::wstring::npos;
	}
}
