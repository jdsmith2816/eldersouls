#include "DeathPresentation.h"
#include "DeathTasks.h"
#include <array>
#include <cstring>
#include <mutex>

namespace DeathPresentation
{
	namespace
	{
		constexpr auto menuName = "ElderSoulsDeathMenu";
		constexpr std::array names{ "youDied", "black" };
		struct Layer
		{
			float alpha{};
			float milliseconds{};
			std::int32_t request{};
			std::int32_t displayed{};
		};
		std::mutex mutex;
		std::array<Layer, 2> layers;
		std::int32_t nextRequest{};

		bool WantsVisibleLayer()
		{
			std::lock_guard lock(mutex);
			return std::ranges::any_of(layers, [](const Layer& layer) { return layer.alpha > 0; });
		}

		class MenuSink final : public RE::BSTEventSink<RE::MenuOpenCloseEvent>
		{
			RE::BSEventNotifyControl ProcessEvent(const RE::MenuOpenCloseEvent* event, RE::BSTEventSource<RE::MenuOpenCloseEvent>*) override
			{
				if (event && ((!event->opening && event->menuName == menuName) ||
					event->menuName == RE::LoadingMenu::MENU_NAME || (event->opening && event->menuName == RE::HUDMenu::MENU_NAME))) {
					DeathTasks::queue.Push(EnsureOpen);
				}
				return RE::BSEventNotifyControl::kContinue;
			}
		} menuSink;

		class Menu final : public RE::IMenu
		{
		public:
			Menu()
			{
				{
					std::lock_guard lock(mutex);
					for (auto& layer : layers) layer.displayed = 0;
				}
				depthPriority = RE::UI_DEPTH_PRIORITY::kMessage;
				menuFlags.set(RE::UI_MENU_FLAGS::kRequiresUpdate, RE::UI_MENU_FLAGS::kAdvancesUnderPauseMenu,
					RE::UI_MENU_FLAGS::kRendersUnderPauseMenu);
				fxDelegate.reset(new RE::FxDelegate());
				fxDelegate->RegisterHandler(this);
				if (!RE::BSScaleformManager::GetSingleton()->LoadMovieEx(this, "ElderSouls/DeathScreen",
					RE::GFxMovieView::ScaleModeType::kNoScale, [this](RE::GFxMovieDef* definition) {
						definition->SetState(RE::GFxState::StateType::kExternalInterface, fxDelegate.get());
					})) logger::error("Death presentation movie could not be loaded");
				logger::info("Death menu created: movie={}, thread={}", uiMovie != nullptr, GetCurrentThreadId());
			}

			static RE::IMenu* Create() { return new Menu(); }

			void Accept(RE::FxDelegateHandler::CallbackProcessor* processor) override
			{
				processor->Process("DeathScreenReady", Ready);
				processor->Process("DeathScreenLayerDone", Done);
				processor->Process("DeathScreenError", Error);
			}

			RE::UI_MESSAGE_RESULTS ProcessMessage(RE::UIMessage& message) override
			{
				if ((message.type == RE::UI_MESSAGE_TYPE::kHide || message.type == RE::UI_MESSAGE_TYPE::kForceHide) &&
					(OwnsDeath() || WantsVisibleLayer())) return RE::UI_MESSAGE_RESULTS::kHandled;
				return RE::IMenu::ProcessMessage(message);
			}

			void AdvanceMovie(float interval, std::uint32_t) override
			{
				UpdateOwnership();
				if (!uiMovie) return;
				if (ready) {
					std::array<Layer, 2> desired;
					{ std::lock_guard lock(mutex); desired = layers; }
					for (std::size_t i = 0; i < desired.size(); ++i) {
						if (sent[i] == desired[i].request) continue;
						std::array<RE::GFxValue, 4> arguments{ RE::GFxValue(names[i]), RE::GFxValue(desired[i].alpha),
							RE::GFxValue(desired[i].milliseconds), RE::GFxValue(desired[i].request) };
						uiMovie->Invoke("_root.setLayer", nullptr, arguments.data(), 4);
						sent[i] = desired[i].request;
					}
				}
				uiMovie->Advance(interval);
			}

			void PostDisplay() override
			{
				RE::IMenu::PostDisplay();
				std::lock_guard lock(mutex);
				for (std::size_t i = 0; i < layers.size(); ++i) {
					if (completed[i] == layers[i].request) layers[i].displayed = completed[i];
				}
				if (!OwnsDeath() && std::ranges::all_of(layers, [](const Layer& layer) {
					return layer.alpha == 0 && layer.displayed == layer.request;
				})) RE::UIMessageQueue::GetSingleton()->AddMessage(menuName, RE::UI_MESSAGE_TYPE::kHide, nullptr);
			}

		private:
			static void Ready(const RE::FxDelegateArgs& arguments)
			{
				auto menu = static_cast<Menu*>(arguments.GetHandler());
				menu->ready = true;
				menu->sent.fill(-1);
				logger::info("Death presentation texture ready");
			}
			static void Done(const RE::FxDelegateArgs& arguments)
			{
				if (arguments.GetArgCount() != 3 || !arguments[0].IsString() || !arguments[1].IsNumber() || !arguments[2].IsNumber()) return;
				auto menu = static_cast<Menu*>(arguments.GetHandler());
				std::lock_guard lock(mutex);
				for (std::size_t i = 0; i < layers.size(); ++i) {
					if (std::string_view(arguments[0].GetString()) == names[i] &&
						arguments[2].GetNumber() == layers[i].request && arguments[1].GetNumber() == layers[i].alpha)
						menu->completed[i] = layers[i].request;
				}
			}
			static void Error(const RE::FxDelegateArgs& arguments)
			{
				logger::error("Death presentation error: {}", arguments.GetArgCount() && arguments[0].IsString() ? arguments[0].GetString() : "unknown");
			}
			bool ready{};
			std::array<std::int32_t, 2> sent{ -1, -1 }, completed{ -1, -1 };
		};

		std::int32_t SetDeathLayer(RE::StaticFunctionTag*, std::string name, float alpha, float seconds)
		{
			std::lock_guard lock(mutex);
			for (std::size_t i = 0; i < names.size(); ++i) {
				if (_stricmp(name.c_str(), names[i]) == 0) {
					layers[i] = { std::clamp(alpha, 0.0F, 1.0F), std::max(0.0F, seconds) * 1000.0F, ++nextRequest, 0 };
					DeathTasks::queue.Push(EnsureOpen);
					return nextRequest;
				}
			}
			return 0;
		}

		bool IsDeathLayerDisplayed(RE::StaticFunctionTag*, std::int32_t request)
		{
			std::lock_guard lock(mutex);
			return request > 0 && std::ranges::any_of(layers, [request](const Layer& layer) { return layer.displayed == request; });
		}
	}

	void Reset()
	{
		std::lock_guard lock(mutex);
		for (auto& layer : layers) layer = { 0, 0, ++nextRequest, 0 };
	}

	void Install()
	{
		RE::UI::GetSingleton()->Register(menuName, Menu::Create);
		RE::UI::GetSingleton()->AddEventSink<RE::MenuOpenCloseEvent>(&menuSink);
	}

	void EnsureOpen()
	{
		if ((OwnsDeath() || WantsVisibleLayer()) && !RE::UI::GetSingleton()->IsMenuOpen(menuName)) {
			RE::UIMessageQueue::GetSingleton()->AddMessage(menuName, RE::UI_MESSAGE_TYPE::kShow, nullptr);
		}
	}

	void ClearDeathPresentation(RE::StaticFunctionTag*)
	{
		Reset();
		SKSE::GetTaskInterface()->AddUITask([] {
			if (OwnsDeath()) return;
			auto menu = RE::UI::GetSingleton()->GetMenu(menuName);
			if (menu && menu->uiMovie) menu->uiMovie->Invoke("_root.clear", nullptr, nullptr, 0);
			RE::UIMessageQueue::GetSingleton()->AddMessage(menuName, RE::UI_MESSAGE_TYPE::kHide, nullptr);
		});
	}

	void HoldBlack()
	{
		SetDeathLayer(nullptr, "black", 1.0F, 0.0F);
	}

	void Register(RE::BSScript::IVirtualMachine* vm)
	{
		vm->RegisterFunction("SetDeathLayer", "ESDeathNative", SetDeathLayer);
		vm->RegisterFunction("IsDeathLayerDisplayed", "ESDeathNative", IsDeathLayerDisplayed);
		vm->RegisterFunction("ClearDeathPresentation", "ESDeathNative", ClearDeathPresentation);
	}
}
