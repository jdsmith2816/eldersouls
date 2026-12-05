// Stagger Direction Fix: a magic stagger pushes its target away from the caster.
//
// Actor::Stagger sets the behavior variable staggerDirection from the stagger's source, and a stagger magic effect
// has none, so the engine writes 0 (straight back). When a magic effect with the Stagger archetype is applied to a
// living actor, the caster's bearing from the target's heading is stored in the target's behavior variable
// Maxsu_modifiedStaggerDirection; every later write of exactly 0 to a graph's staggerDirection writes the stored
// value instead. The mod's behavior patch declares that variable.

namespace
{
	constexpr auto kStaggerDirection = "staggerDirection"sv;
	constexpr auto kStoredDirection = "Maxsu_modifiedStaggerDirection";

	// Fraction of a clockwise turn from the target's heading to the caster: 0 ahead, 0.25 right, 0.5 behind.
	float Bearing(const RE::TESObjectREFR* a_caster, const RE::TESObjectREFR* a_target)
	{
		static const float pi = std::acos(-1.0f);
		const auto& from = a_caster->data.location;
		const auto& to = a_target->data.location;
		float degrees = (std::atan2(from.x - to.x, from.y - to.y) - a_target->data.angle.z) * (180.0f / pi);
		if (degrees < -180.0f) {
			degrees += 360.0f;
		}
		if (degrees > 180.0f) {
			degrees -= 360.0f;
		}
		if (degrees < 0.0f) {
			degrees += 360.0f;
		}
		return degrees / 360.0f;
	}

	// Writes through the graph manager's variable cache. An actor's graph-variable read adds the variable to that
	// cache while the cache has room, so nothing is written when the variable does not exist, the cache is full, or
	// the actor has no graph manager. The manager's update lock keeps the variable value set alive, and the cache's
	// graph lock (AE) protects the entries. This is the engine's lock order during graph teardown and cache rebuild.
	void StoreDirection(RE::Actor* a_actor, float a_direction)
	{
		const RE::BSFixedString name{ kStoredDirection };
		float current;
		RE::BSTSmartPointer<RE::BSAnimationGraphManager> manager;
		if (!a_actor->GetAnimationGraphManager(manager) || !manager) return;
		RE::BSSpinLockGuard updateGuard(manager->GetRuntimeData().updateLock);
		if (!a_actor->GetGraphVariableFloat(name, current)) return;
		auto& cache = manager->variableCache;
		const auto write = [&] {
			for (auto& entry : cache.variableCache) {
				if (entry.variableName == name && entry.variable) {
					entry.variable->f = a_direction;
					return;
				}
			}
		};
		if (const auto lock = cache.GetGraphLock()) {
			RE::BSSpinLockGuard guard(*lock);
			write();
		} else {
			write();
		}
	}

	class EffectApplied final : public RE::BSTEventSink<RE::TESMagicEffectApplyEvent>
	{
	public:
		RE::BSEventNotifyControl ProcessEvent(const RE::TESMagicEffectApplyEvent* a_event, RE::BSTEventSource<RE::TESMagicEffectApplyEvent>* a_source) override
		{
			constexpr auto done = RE::BSEventNotifyControl::kContinue;
			if (!a_event || !a_source) {
				return done;
			}
			const auto caster = a_event->caster.get();
			if (!caster || !caster->Get3D2()) {
				return done;
			}
			const auto ref = a_event->target.get();
			if (!ref || !ref->Get3D2()) {
				return done;
			}
			const auto target = ref->As<RE::Actor>();
			if (!target || target->IsDead(true)) {
				return done;
			}
			float current;
			if (!target->GetGraphVariableFloat(RE::BSFixedString{ kStaggerDirection }, current)) {
				return done;
			}
			const auto effect = RE::TESForm::LookupByID<RE::EffectSetting>(a_event->magicEffect);
			if (!effect || !effect->HasArchetype(RE::EffectSetting::Archetype::kStagger)) {
				return done;
			}
			StoreDirection(target, caster->formID == target->formID ? 0.0f : Bearing(caster, target));
			return done;
		}
	};

	using SetGraphFloat = bool(RE::BShkbAnimationGraph*, const RE::BSFixedString&, float);
	SetGraphFloat* g_setGraphFloat;

	// Sets one graph's float variable; a graph manager calls it once per graph. The name is the first member of
	// the manager's argument block, which is what the second parameter points at.
	bool SetGraphFloatOnGraph(RE::BShkbAnimationGraph* a_graph, const RE::BSFixedString& a_name, float a_value)
	{
		if (a_value == 0.0f && std::string_view{ a_name.c_str() } == kStaggerDirection) {
			const auto root = a_graph ? a_graph->rootNode : nullptr;
			const auto ref = root ? REL::RelocateMember<RE::TESObjectREFR*>(root, 0xF8) : nullptr;
			float stored{};
			if (ref && ref->GetGraphVariableFloat(RE::BSFixedString{ kStoredDirection }, stored)) {
				a_value = stored;
			}
		}
		return g_setGraphFloat(a_graph, a_name, a_value);
	}

	struct Site
	{
		REL::RelocationID           function;
		std::ptrdiff_t              seOffset;
		std::ptrdiff_t              aeOffset;
		std::array<std::uint8_t, 5> seBytes;
		std::array<std::uint8_t, 5> aeBytes;

		std::uintptr_t Address() const { return function.address() + REL::Relocate(seOffset, aeOffset); }
	};

	// A graph manager sets a float behavior variable with a loop that calls the per-graph setter for each of its
	// graphs. IAnimationGraphManagerHolder::SetGraphVariableFloat runs it on the holder's manager (Actor::Stagger and
	// ObjectReference.SetAnimationVariableFloat go this way); Actor.SetSubGraphFloatVariable runs it on each dependent
	// manager. 1.5.97 keeps the loop in one function that both paths call; 1.6.1170 inlines it into each. The first
	// row is the per-graph call in the 1.5.97 loop and in the 1.6.1170 holder path. The second row is the
	// dependent-manager path: in 1.5.97 its call into the shared loop, which the first row covers, and in 1.6.1170
	// the per-graph call in its inlined copy.
	constexpr Site kSites[]{
		{ RELOCATION_ID(32184, 32933), 0xA5, 0xC5, { 0xE8, 0x86, 0x1E, 0x60, 0x00 }, { 0xE8, 0x76, 0x8D, 0x66, 0x00 } },
		{ RELOCATION_ID(53983, 54814), 0x9C, 0xF1, { 0xE8, 0xBF, 0xDC, 0xB9, 0xFF }, { 0xE8, 0xBA, 0x37, 0x1C, 0x00 } },
	};

	bool Install()
	{
		const bool ae = REL::Module::IsAE();
		for (const auto& site : kSites) {
			const auto& expected = ae ? site.aeBytes : site.seBytes;
			if (!std::equal(expected.begin(), expected.end(), reinterpret_cast<const std::uint8_t*>(site.Address()))) {
				logger::error("Unexpected code at {:X}; MaxsuStaggerDirectionFix is not installed.", site.Address() - REL::Module::get().base());
				return false;
			}
		}
		const std::span<const Site> sites{ kSites };
		const auto patched = ae ? sites : sites.first(1);
		for (const auto& site : patched) {
			g_setGraphFloat = reinterpret_cast<SetGraphFloat*>(SKSE::GetTrampoline().write_call<5>(site.Address(), SetGraphFloatOnGraph));
		}
		logger::info("Hooked {} per-graph float setter calls.", patched.size());
		return true;
	}
}

SKSEPluginLoad(const SKSE::LoadInterface* a_skse)
{
	SKSE::Init(a_skse, { .logName = "MaxsuStaggerDirFix", .trampoline = true, .trampolineSize = 14 * std::size(kSites) });
	if (!Install()) {
		return false;
	}
	const auto holder = RE::ScriptEventSourceHolder::GetSingleton();
	if (!holder) {
		logger::error("ScriptEventSourceHolder is unavailable.");
		return false;
	}
	static EffectApplied sink;
	holder->AddEventSink<RE::TESMagicEffectApplyEvent>(&sink);
	return true;
}
