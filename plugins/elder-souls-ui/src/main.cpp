// The mount stamina meter is adapted from Horse Stamina HUD (https://github.com/Exit-9B/Horse-Stamina-HUD):
//
// MIT License
//
// Copyright (c) 2021-2022 Parapets
//
// Permission is hereby granted, free of charge, to any person obtaining a copy
// of this software and associated documentation files (the "Software"), to deal
// in the Software without restriction, including without limitation the rights
// to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
// copies of the Software, and to permit persons to whom the Software is
// furnished to do so, subject to the following conditions:
//
// The above copyright notice and this permission notice shall be included in all
// copies or substantial portions of the Software.
//
// THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
// IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
// FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
// AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
// LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
// OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
// SOFTWARE.

#include <algorithm>
#include <array>
#include <optional>

#include "MenuDiorama.h"

namespace
{
	struct Meter
	{
		float current;
		float maximum;
	};

	using FillPct = float(RE::ActorValueMeter*);
	FillPct* originalFillPct{};
	bool breathAvailable{};
	RE::Setting* breathBase{};
	RE::Setting* breathMult{};

	// ActorValueMeter::GetFillPct's own formula (AE 51660), applied to the player's mount.
	std::optional<Meter> MountStamina()
	{
		auto player = RE::PlayerCharacter::GetSingleton();
		RE::NiPointer<RE::Actor> mount;
		if (!player || !player->IsOnMount() || !player->GetMount(mount) || !mount) return std::nullopt;
		const float value = mount->AsActorValueOwner()->GetActorValue(RE::ActorValue::kStamina);
		return Meter{ std::max(value, 0.0f),
			value - mount->GetActorValueModifier(RE::ACTOR_VALUE_MODIFIER::kDamage, RE::ActorValue::kStamina) };
	}

	float MountFillPct(RE::ActorValueMeter* meter)
	{
		if (meter->actorValue == RE::ActorValue::kStamina) {
			if (const auto mount = MountStamina()) return mount->maximum != 0.0f ? mount->current / mount->maximum * 100.0f : 0.0f;
		}
		return originalFillPct(meter);
	}

	std::optional<Meter> Breath()
	{
		auto player = RE::PlayerCharacter::GetSingleton();
		if (!player || !breathBase || !breathMult) return std::nullopt;
		const auto& data = player->GetActorRuntimeData();
		if (!data.boolFlags.all(RE::Actor::BOOL_FLAGS::kUnderwater) || !data.currentProcess) return std::nullopt;
		// The swim update (AE 37348) and the full-breath test (AE 37213) both size the pool for 50.
		return Meter{ data.currentProcess->GetBreathTimer(), breathBase->GetFloat() + 50.0f * breathMult->GetFloat() };
	}

	template <std::optional<Meter> (*Read)()>
	class Getter final : public RE::GFxFunctionHandler
	{
	public:
		void Call(Params& params) override
		{
			const auto meter = Read();
			if (!meter) return;
			params.movie->CreateObject(params.retVal);
			params.retVal->SetMember("current", meter->current);
			params.retVal->SetMember("maximum", meter->maximum);
		}
	};

	template <std::optional<Meter> (*Read)()>
	void Expose(RE::GFxMovieView* view, RE::GFxValue* root, const char* name)
	{
		RE::GFxValue function;
		auto handler = new Getter<Read>;
		view->CreateFunction(&function, handler);
		handler->Release();
		root->SetMember(name, function);
	}

	bool RegisterScaleform(RE::GFxMovieView* view, RE::GFxValue* root)
	{
		if (originalFillPct) Expose<MountStamina>(view, root, "MountStamina");
		if (breathAvailable) Expose<Breath>(view, root, "Breath");
		return true;
	}

	// Looks IDs up without CommonLib's fatal path, so a missing ID disables only its feature.
	template <std::size_t N>
	std::array<std::uintptr_t, N> AddressesOf(const std::array<std::uint64_t, N>& ids)
	{
		std::array<std::uintptr_t, N> found{};
		const auto base = REL::Module::get().base();
		for (const auto& mapping : REL::Offset2ID{}) {
			for (std::size_t i = 0; i < N; ++i) {
				if (mapping.id == ids[i]) found[i] = base + mapping.offset;
			}
		}
		for (std::size_t i = 0; i < N; ++i) {
			if (!found[i]) logger::error("Address Library has no ID {}; the feature that needs it is disabled", ids[i]);
		}
		return found;
	}

	struct VtableSlot
	{
		REL::RelocationID vtable;
		std::size_t       seSlot;
		std::size_t       aeSlot;
	};
	constexpr VtableSlot fillPctSlot{ RELOCATION_ID(268822, 215374), 5, 5 };

	void Install()
	{
		const auto addresses = AddressesOf(std::array{ fillPctSlot.vtable.id(), RELOCATION_ID(50765, 51660).id(),
			RELOCATION_ID(37757, 38702).id(), RELOCATION_ID(37524, 38469).id(), RELOCATION_ID(38369, 39352).id() });
		breathAvailable = addresses[4] != 0;
		if (!addresses[0] || !addresses[1] || !addresses[2] || !addresses[3]) return;
		const auto slot = addresses[0] + fillPctSlot.aeSlot * sizeof(std::uintptr_t);
		const auto found = *reinterpret_cast<const std::uintptr_t*>(slot);
		if (found != addresses[1]) {
			logger::error("Mount stamina hook disabled: ActorValueMeter slot {} holds {:X}, expected {:X}", fillPctSlot.aeSlot, found, addresses[1]);
			return;
		}
		originalFillPct = reinterpret_cast<FillPct*>(addresses[1]);
		REL::safe_write(slot, reinterpret_cast<std::uintptr_t>(&MountFillPct));
	}
}

SKSEPluginLoad(const SKSE::LoadInterface* skse)
{
	SKSE::Init(skse, { .logName = "ElderSoulsUI", .trampoline = true, .trampolineSize = 56 });
	if (REL::Module::get().version() != SKSE::RUNTIME_SSE_1_6_1170) return false;
	if (!MenuDiorama::Install()) logger::error("Main-menu hooks disabled; HUD feeds remain available.");
	Install();
	SKSE::GetMessagingInterface()->RegisterListener([](SKSE::MessagingInterface::Message* message) {
		MenuDiorama::OnMessage(message->type);
		if (message->type != SKSE::MessagingInterface::kDataLoaded) return;
		auto settings = RE::GameSettingCollection::GetSingleton();
		breathBase = settings->GetSetting("fActorSwimBreathBase");
		breathMult = settings->GetSetting("fActorSwimBreathMult");
		logger::info("Elder Souls UI feed: mount stamina {}, breath {}", originalFillPct ? "on" : "off",
			breathAvailable && breathBase && breathMult ? "on" : "off");
	});
	return SKSE::GetScaleformInterface()->Register(RegisterScaleform, "ElderSoulsUI");
}
