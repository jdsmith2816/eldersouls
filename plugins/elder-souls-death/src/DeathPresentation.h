#pragma once

namespace DeathPresentation
{
	void Install();
	void UpdateOwnership();
	bool OwnsDeath();
	void EnsureOpen();
	void Reset();
	void HoldBlack();
	void Register(RE::BSScript::IVirtualMachine* vm);
}
