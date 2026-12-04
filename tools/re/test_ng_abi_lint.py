"""Fixtures for the NG ABI lint's command-visible findings."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import ng_abi_lint as lint


class NgAbiLintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules, cls.shadows, cls.headers = lint.load_rules()

    def accessors(self, source, declarations=""):
        return [hit.accessor for hit in lint.Scanner(
            source, self.rules, self.shadows, "\n".join(self.headers) + declarations
        ).scan()]

    def test_direct_virtual_and_inherited_calls(self):
        for typ in ("Actor", "Character", "PlayerCharacter"):
            with self.subTest(typ=typ):
                self.assertEqual(self.accessors(f"void f(RE::{typ}* actor) {{ actor->GetActorValue(RE::ActorValue::kHealth); }}"), ["AsActorValueOwner"])
        self.assertEqual(self.accessors("void f(RE::Actor& actor) { actor.IsSprinting(); }"), ["AsActorState"])
        self.assertEqual(self.accessors("void f(RE::Actor* actor) { actor->HasMagicEffect(nullptr); }"), ["AsMagicTarget"])
        self.assertEqual(self.accessors("void f(RE::Actor* actor) { actor->CanStrafe(); }"), ["AsActorState"])
        self.assertEqual(self.accessors("void f(RE::Actor* actor) { actor->Unk_01(); }"), ["AsIPostAnimationChannelUpdateFunctor"])
        self.assertEqual(self.accessors("void f(RE::PlayerCharacter* p, RE::BSTEventSink<RE::BGSActorDeathEvent>* sink) { p->AddEventSink<RE::BGSActorDeathEvent>(sink); }"), ["AsBGSActorDeathEventSource"])
        self.assertEqual(self.accessors("void f(RE::Actor* a, const RE::BSTransformDeltaEvent* e) { a->ProcessEvent(e, nullptr); }"), ["AsBSTransformDeltaEventSink"])
        self.assertEqual(self.accessors("void f(RE::NiPointer<RE::Actor> actor) { actor->GetActorValue({}); }"), ["AsActorValueOwner"])
        self.assertEqual(self.accessors("void f(RE::Actor* actor) { actor->RE::ActorState::IsSneaking(); }"), ["AsActorState"])
        self.assertEqual(self.accessors("void f() { auto fn = [](RE::Actor* actor) { actor->GetActorValue({}); }; }"), ["AsActorValueOwner"])

    def test_auto_alias_smart_pointer_and_returned_actor(self):
        self.assertEqual(self.accessors("void f(RE::Actor* actor) { auto alias = actor; alias->GetBaseActorValue({}); }"), ["AsActorValueOwner"])
        self.assertEqual(self.accessors("void f() { auto player = RE::PlayerCharacter::GetSingleton(); player->SetActorValue({}, 1); }"), ["AsActorValueOwner"])
        self.assertEqual(self.accessors("void f(RE::ActorHandle handle) { auto actor = handle.get(); actor->IsSwimming(); }"), ["AsActorState"])
        self.assertEqual(self.accessors("void f(RE::NiPointer<RE::Actor> actor) { actor.get()->IsSprinting(); }"), ["AsActorState"])
        self.assertEqual(self.accessors("RE::Actor* GetActor(); void f() { GetActor()->GetActorValue({}); }"), ["AsActorValueOwner"])
        self.assertEqual(self.accessors("void f(RE::TESObjectREFR* ref) { ref->As<RE::Actor>()->GetActorValue({}); }"), ["AsActorValueOwner"])

    def test_implicit_upcasts(self):
        self.assertEqual(self.accessors("void f(RE::Actor* actor) { RE::ActorValueOwner* owner = actor; }"), ["AsActorValueOwner"])
        self.assertEqual(self.accessors("void f(RE::Actor* actor) { RE::MagicTarget* target{actor}; }"), ["AsMagicTarget"])
        self.assertEqual(self.accessors("void f(RE::Actor* actor, RE::ActorState* state) { state = actor; }"), ["AsActorState"])
        self.assertEqual(self.accessors("void f(RE::Actor& actor) { RE::ActorValueOwner& owner = actor; }"), ["AsActorValueOwner"])
        self.assertEqual(self.accessors("RE::ActorState* f(RE::Actor* actor) { return actor; }"), ["AsActorState"])
        self.assertEqual(self.accessors("void take(RE::MagicTarget*); void f(RE::Actor* actor) { take(actor); }"), ["AsMagicTarget"])
        self.assertEqual(self.accessors("void f(RE::Actor* actor) { take(5, actor); }", "void take(int, RE::ActorValueOwner*);"), ["AsActorValueOwner"])
        self.assertEqual(self.accessors("void f(RE::PlayerCharacter* p) { RE::BSTEventSource<RE::BGSActorCellEvent>* source = p; }"), ["AsBGSActorCellEventSource"])
        self.assertEqual(self.accessors("void f(RE::Actor* actor) { RE::IMovementState* state = actor; }"), ["AsActorState"])
        self.assertEqual(self.accessors("void f(RE::Actor* actor) { RE::MagicTarget* target(actor); }"), ["AsMagicTarget"])

    def test_aliases_fields_and_relocated_function_arguments(self):
        self.assertEqual(self.accessors("using ActorPtr = RE::Actor*; void f(ActorPtr actor) { actor->GetActorValue({}); }"), ["AsActorValueOwner"])
        self.assertEqual(self.accessors("struct State { RE::Actor* actor; }; void f(State* state) { state->actor->GetActorValue({}); }"), ["AsActorValueOwner"])
        self.assertEqual(self.accessors("using Apply = void(RE::MagicTarget*, float); REL::Relocation<Apply> apply; void f(RE::Actor* actor) { apply(actor, 1); }"), ["AsMagicTarget"])
        self.assertEqual(self.accessors("void f(RE::Actor* actor) { static_cast<const RE::ActorValueOwner*>(actor); }"), ["AsActorValueOwner"])

    def test_explicit_upcasts(self):
        for cast in ("static_cast", "reinterpret_cast"):
            with self.subTest(cast=cast):
                self.assertEqual(self.accessors(f"void f(RE::Actor* actor) {{ auto owner = {cast}<RE::ActorValueOwner*>(actor); }}"), ["AsActorValueOwner"])
        self.assertEqual(self.accessors("void f(RE::Actor& actor) { auto& state = static_cast<RE::ActorState&>(actor); }"), ["AsActorState"])

    def test_accessors_and_existing_base_pointers_are_safe(self):
        source = """
        void take(RE::MagicTarget*);
        void f(RE::Actor* actor, RE::ActorValueOwner* owner, RE::ActorState& state) {
            actor->AsActorValueOwner()->GetActorValue({});
            auto adjusted = actor->AsActorState();
            adjusted->IsSwimming();
            owner->GetActorValue({});
            state.IsSprinting();
            take(actor->AsMagicTarget());
            RE::ActorValueOwner* p = actor->AsActorValueOwner();
            auto ok = static_cast<RE::ActorValueOwner*>(p);
        }
        """
        self.assertEqual(self.accessors(source), [])

    def test_nonvirtual_actor_shadows_and_fixed_bases_are_safe(self):
        self.assertEqual(self.accessors("void f(RE::Actor* a, RE::PlayerCharacter* p) { a->IsSneaking(); p->IsRunning(); a->GetGraphVariableFloat({}, {}); a->GetMagicCaster({}); a->GetMagicTarget(); }"), [])
        self.assertEqual(self.accessors("void take(RE::TESObjectREFR*); void f(RE::Actor* a) { take(a); }"), [])
        self.assertEqual(self.accessors("void f(RE::TESObjectREFR* ref) { ref->GetActorValue({}); }"), [])

    def test_unrelated_types_comments_strings_and_scopes_are_safe(self):
        source = '''
        struct Other { void GetActorValue(); };
        void f(RE::Actor* actor) { actor->AsActorState()->IsSwimming(); }
        void g(Other* actor) {
            actor->GetActorValue();
            // actor->GetActorValue();
            auto text = "actor->GetActorValue()";
            auto raw = R"cpp(actor->GetActorValue())cpp";
        }
        '''
        self.assertEqual(self.accessors(source), [])
        self.assertEqual(self.accessors("void take(RE::Actor*); void take(RE::MagicTarget*); void f(RE::Actor* actor) { take(actor); }"), [])

    def test_quest_is_running_is_rejected(self):
        for source in ("void f(RE::TESQuest* quest) { quest->IsRunning(); }",
                       "void f(const RE::TESQuest& quest) { if (quest.IsRunning()) {} }",
                       "void f(RE::TESForm* form) { form->As<RE::TESQuest>()->IsRunning(); }",
                       "void f() { auto quest = RE::TESForm::LookupByID<RE::TESQuest>(0x14); quest->IsRunning(); }",
                       "void f() { RE::TESForm::LookupByEditorID<RE::TESQuest>(\"DA01\")->IsRunning(); }",
                       "void f(RE::TESQuest* quest) { quest->RE::TESQuest::IsRunning(); }"):
            with self.subTest(source=source):
                self.assertEqual(self.accessors(source), ["PapyrusQuestRunning"])
        self.assertEqual(self.accessors(
            "void f(RE::TESQuest* quest, RE::Actor* actor, RE::ActorState* state) {"
            " quest->IsStopping(); actor->IsRunning(); state->IsRunning(); /* quest->IsRunning() */ }"), [])

    def test_quest_is_running_names_the_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "main.cpp"
            path.write_text("bool f(RE::TESQuest* q)\n{\n return q->IsRunning();\n}\n", encoding="utf-8")
            result = subprocess.run([sys.executable, str(Path(lint.__file__)), str(path)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("main.cpp:3: TESQuest::IsRunning is NG's !IsStopping() && !promoteTask", result.stdout)
            self.assertIn("plugins/elder-souls-death/src/QuestRunning.h); use PapyrusQuestRunning()", result.stdout)

    def test_cross_file_declaration_and_command_exit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "api.h").write_text("void take(RE::MagicTarget*);", encoding="utf-8")
            path = root / "main.cpp"
            path.write_text("void f(RE::Actor* a) {\n take(a);\n}\n", encoding="utf-8")
            result = subprocess.run([sys.executable, str(Path(lint.__file__)), str(root)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("main.cpp:2:", result.stdout)
            self.assertIn("use AsMagicTarget()", result.stdout)
            path.write_text("void f(RE::Actor* a) { take(a->AsMagicTarget()); }", encoding="utf-8")
            result = subprocess.run([sys.executable, str(Path(lint.__file__)), str(root)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
