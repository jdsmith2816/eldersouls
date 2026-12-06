from test_entry_acceptances import Boundary, controller


class PromptBoundary(Boundary):
    def __init__(self, script, *, expire_after_check=False, choice=0):
        super().__init__(script)
        self.fields["::entrywarning_var"] = "entry-message"
        self.domain = 5
        self.pending = True
        self.claimed = False
        self.expire_after_check = expire_after_check
        self.choice = choice
        self.travel_count = 0
        self.entry_messages = []
        self.load_generation = 1
        self.after_claim = None

    def external(self, target, function, args):
        function = function.casefold()
        if target == "self" and function in {"warnedoraccepted", "acceptentry", "replaced"}:
            return self.call(function, *args)
        if target == "esdeathnative":
            if function == "loadgeneration":
                return self.load_generation
            if function == "isentryrequestpending":
                pending = self.pending
                if self.expire_after_check:
                    self.pending = False
                    self.travel_count += 1
                return pending
            if function == "claimentryprompt":
                if not self.pending or self.claimed:
                    return False
                self.claimed = True
                if self.after_claim:
                    self.after_claim()
                return True
            if function == "completeentryconfirmation":
                if not self.pending:
                    return False
                if not args[1]:
                    self.pending = False
                return True
            if function == "continueentryconfirmation":
                assert self.pending and self.claimed
                self.pending = False
                self.travel_count += 1
                return None
        if target == "entry-message" and function == "show":
            self.entry_messages.append({"claimed": self.claimed, "already_travelled": self.travel_count})
            return self.choice
        return super().external(target, function, args)


def test_expiry_between_pending_check_and_show_does_not_show_after_travel(controller):
    vm = PromptBoundary(controller, expire_after_check=True)
    vm.call("RequestEntryConfirmation", "door", 5, 41)
    assert vm.travel_count == 1
    assert vm.entry_messages == []
    assert not vm.fields["entrypromptopen"]


def test_claimed_entry_confirms_before_one_travel(controller):
    vm = PromptBoundary(controller)
    vm.call("RequestEntryConfirmation", "door", 5, 41)
    assert vm.entry_messages == [{"claimed": True, "already_travelled": 0}]
    assert vm.travel_count == 1
    assert not vm.fields["entrypromptopen"]


def test_claimed_entry_cancel_does_not_travel(controller):
    vm = PromptBoundary(controller, choice=1)
    vm.call("RequestEntryConfirmation", "door", 5, 41)
    assert vm.entry_messages == [{"claimed": True, "already_travelled": 0}]
    assert vm.travel_count == 0
    assert not vm.fields["entrypromptopen"]


def test_load_after_claim_skips_prompt_without_unlocking_new_prompt(controller):
    vm = PromptBoundary(controller)

    def load():
        vm.load_generation += 1
        vm.fields["generation"] += 1
        vm.pending = False
        vm.fields["entrypromptopen"] = True

    vm.after_claim = load
    vm.call("RequestEntryConfirmation", "door", 5, 41)
    assert vm.entry_messages == []
    assert vm.travel_count == 0
    assert vm.fields["entrypromptopen"]


def test_death_after_claim_skips_prompt(controller):
    vm = PromptBoundary(controller)

    def die():
        vm.fields["generation"] += 1
        vm.fields["respawnphase"] = 1
        vm.pending = False

    vm.after_claim = die
    vm.call("RequestEntryConfirmation", "door", 5, 41)
    assert vm.entry_messages == []
    assert vm.travel_count == 0
    assert not vm.fields["entrypromptopen"]
