#pragma once

namespace EntryWarnings
{
	bool Install(std::uintptr_t pickAddress, std::uintptr_t activateAddress);
	void DataLoaded(bool warningsAvailable);
	void WorldLoaded();
	void CancelPending();
	void Reset();
	void Save(SKSE::SerializationInterface* serial);
	bool LoadRecord(SKSE::SerializationInterface* serial, std::uint32_t type, std::uint32_t version, std::uint32_t length);
	void Register(RE::BSScript::IVirtualMachine* vm);
}
