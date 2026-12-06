import json
import operator
import os
from pathlib import Path

import pytest

from compile_scripts import ROOT, MO2, compile_source, local_path
from scan.papyrus import pex


@pytest.fixture(scope="module")
def controller(tmp_path_factory):
    try:
        compiler = local_path("steam_game") / "Papyrus Compiler/PapyrusCompiler.exe"
    except SystemExit:
        pytest.skip("Creation Kit Papyrus compiler is not configured")
    if not compiler.is_file():
        pytest.skip("Creation Kit Papyrus compiler is not configured")
    manifest = ROOT / ".scratch/death-entry/script-overrides.json"
    generated = ROOT / ".scratch/death-fix/generated-source"
    if not manifest.is_file() or not generated.is_dir():
        pytest.skip("Canonical Death declaration inputs have not been generated")
    output = tmp_path_factory.mktemp("entry-acceptances")
    source = Path(os.environ.get("ES_DEATH_ENTRY_SOURCE", ROOT / "tools/recreate/death/src/ElderSouls_DeathScript.psc")).resolve()
    roots = json.loads(manifest.read_text())["declaration_roots"]
    imports = [generated, ROOT / "tools/recreate/death/src", ROOT / "plugins/elder-souls-death/scripts/Source",
               MO2 / "mods/SKSE Scripts (1.6.1170)/Scripts/Source", *(ROOT / path for path in roots),
               ROOT / ".scratch/stock-1170/Data/Source/Scripts",
               MO2 / "mods/Papyrus Extender (1.6.1170)/Source/scripts"]
    compiled = compile_source(source, output, imports, compiler, ROOT / "tools/fix/rom/Classic.flg")
    return pex(compiled.read_bytes())["objects"][0]


class Boundary:
    def __init__(self, script):
        self.functions = {f["name"].casefold(): f for state in script["states"] if state["name"] == "" for f in state["functions"]}
        self.fields = {v["name"].casefold(): v["value"]["value"] for v in script["variables"]}
        self.types = {v["name"].casefold(): v["type"].casefold() for v in script["variables"]}
        self.fields.update({"initialized": True, "::playerref_var": "player", "::realmpolicy_var": "policy",
                            "::warnedlocations_var": "warned", "::norespawnwarning_var": "message"})
        self.cell, self.now, self.domains, self.domain = "source", 0.0, [], -1
        self.unsafe = False
        self.warned, self.shown = set(), []
        self.refreshes = 0
        self.before_cell = None
        self.before_add = None
        self.before_time = None
        self.before_token = None
        self.before_has = None
        self.after_add = None

    @staticmethod
    def token(domain):
        return f"domain-{domain}" if domain >= 0 else None

    @staticmethod
    def default(kind):
        return {"bool": False, "int": 0, "float": 0.0, "string": ""}.get(kind.casefold())

    def load(self):
        self.fields["generation"] += 1
        for name in ("acceptedtokens", "acceptedcells", "acceptedtimes"):
            self.fields[name] = None
        self.fields["warninglocation"] = False
        self.warned.clear()
        self.now = 0.0

    def external(self, target, function, args):
        function = function.casefold()
        if target == "player" and function == "getparentcell":
            callback, self.before_cell = self.before_cell, None
            if callback:
                callback()
            return self.cell
        if target == "utility" and function == "getcurrentrealtime":
            callback, self.before_time = self.before_time, None
            if callback:
                callback()
            return self.now
        if target == "esdeathnative" and function == "domainsat":
            return list(self.domains)
        if target == "esdeathnative" and function == "refreshentrywarnings":
            self.refreshes += 1
            return None
        if target == "policy":
            if function == "entrywarningdomain":
                return self.domain
            if function == "domaintoken":
                callback, self.before_token = self.before_token, None
                if callback:
                    callback()
                return self.token(args[0])
            if function == "domainat":
                return self.domains[0] if self.domains else -1
            if function == "questrecoverydomain":
                return False
        if target == "warned":
            if function == "hasform":
                callback, self.before_has = self.before_has, None
                if callback:
                    callback()
                return args[0] is not None and args[0] in self.warned
            if function == "addform":
                callback, self.before_add = self.before_add, None
                if callback:
                    callback(args[0])
                if args[0] is not None:
                    self.warned.add(args[0])
                callback, self.after_add = self.after_add, None
                if callback:
                    callback()
                return None
        if target == "message" and function == "show":
            self.shown.append(self.domain)
            return 0
        if target == "self" and function == "isunsafeplace":
            return self.unsafe
        if target == "self" and function == "fasttravelvetoed":
            return False
        raise AssertionError((target, function, args))

    def call(self, function, *arguments):
        fn = self.functions[function.casefold()]
        types = self.types | {name.casefold(): kind.casefold() for name, kind in fn["params"] + fn["locals"]}
        local = {name.casefold(): self.default(kind) for name, kind in fn["params"] + fn["locals"]}
        local.update({name.casefold(): value for (name, _), value in zip(fn["params"], arguments)})

        def get(arg):
            if arg["kind"] != 1:
                return arg["value"]
            key = arg["value"].casefold()
            assert key in local or key in self.fields, f"Unknown compiled variable {key}"
            return local[key] if key in local else self.fields[key]

        def put(arg, value):
            key = arg["value"].casefold()
            if key == "::nonevar":
                return
            assert key in local or key in self.fields, f"Unknown compiled destination {key}"
            (local if key in local else self.fields)[key] = value

        binary = {"cmp_eq": operator.eq, "cmp_lt": operator.lt, "cmp_lte": operator.le,
                  "cmp_gt": operator.gt, "cmp_gte": operator.ge, "iadd": operator.add,
                  "fsub": operator.sub}
        pc = 0
        for _ in range(10000):
            if pc >= len(fn["instructions"]):
                return None
            instruction = fn["instructions"][pc]
            op, args = instruction["op"], instruction["args"]
            next_pc = pc + 1
            if op in binary:
                put(args[0], binary[op](get(args[1]), get(args[2])))
            elif op == "assign":
                put(args[0], get(args[1]))
            elif op == "cast":
                value = get(args[1])
                if types[args[0]["value"].casefold()] == "bool":
                    value = bool(value)
                put(args[0], value)
            elif op == "not":
                put(args[0], not get(args[1]))
            elif op == "return":
                return get(args[0])
            elif op in {"jmp", "jmpt", "jmpf"}:
                if op == "jmp" or bool(get(args[0])) == (op == "jmpt"):
                    next_pc = pc + get(args[-1])
            elif op == "array_create":
                kind = types[args[0]["value"].casefold()][:-2]
                put(args[0], [self.default(kind)] * get(args[1]))
            elif op == "array_length":
                put(args[0], len(get(args[1])))
            elif op == "array_getelement":
                index = get(args[2])
                assert 0 <= index < len(get(args[1]))
                put(args[0], get(args[1])[index])
            elif op == "array_setelement":
                index = get(args[1])
                assert 0 <= index < len(get(args[0]))
                get(args[0])[index] = get(args[2])
            elif op == "array_findelement":
                array, value, start = get(args[0]), get(args[2]), get(args[3])
                put(args[1], next((i for i in range(start, len(array)) if array[i] == value), -1))
            elif op in {"callmethod", "callstatic"}:
                if op == "callmethod":
                    target = "self" if args[1]["value"].casefold() == "self" else get(args[1])
                    name = args[0]["value"]
                else:
                    target, name = args[0]["value"].casefold(), args[1]["value"]
                put(args[2], self.external(target, name, [get(arg) for arg in args[4:]]))
            else:
                raise AssertionError(f"Unsupported instruction {op}")
            pc = next_pc
        raise AssertionError("Compiled function did not terminate")

    def arrive(self, domains, warning_domain, unsafe=True):
        self.domains, self.domain, self.unsafe = domains, warning_domain, unsafe
        self.call("WarnLocation", "location")


def test_chamber_acceptance_survives_dream_acceptance(controller):
    vm = Boundary(controller)
    vm.call("AcceptEntry", vm.token(29))
    vm.cell = "chamber"
    vm.call("AcceptEntry", vm.token(28))
    vm.arrive([29], 29)
    assert vm.shown == []
    assert vm.warned == {vm.token(29)}
    vm.arrive([28], 28)
    assert vm.shown == []
    assert vm.warned == {vm.token(29), vm.token(28)}


def test_one_arrival_consumes_all_confirmed_containing_domains(controller):
    vm = Boundary(controller)
    for _ in range(256):
        vm.call("AcceptEntry", vm.token(31))
    vm.call("AcceptEntry", vm.token(32))
    vm.arrive([32, 31], 32)
    assert vm.refreshes > 0
    vm.arrive([32, 31], 32)
    assert vm.shown == []
    assert vm.warned == {vm.token(31), vm.token(32)}


def test_unaccepted_source_domain_still_warns(controller):
    vm = Boundary(controller)
    vm.call("AcceptEntry", vm.token(28))
    vm.arrive([29], 29)
    assert vm.shown == [29]
    vm.arrive([28], 28)
    assert vm.shown == [29]


def test_replay_window_is_per_token_and_does_not_expire_arrival(controller):
    vm = Boundary(controller)
    vm.call("AcceptEntry", vm.token(28))
    vm.cell, vm.now = "second", 5.0
    vm.call("AcceptEntry", vm.token(29))
    vm.cell, vm.now = "source", 9.0
    assert vm.call("WarnedOrAccepted", vm.token(28))
    assert not vm.call("WarnedOrAccepted", vm.token(29))
    vm.cell, vm.now = "second", 11.0
    assert not vm.call("WarnedOrAccepted", vm.token(28))
    assert vm.call("WarnedOrAccepted", vm.token(29))
    vm.cell, vm.now = "third", 12.0
    vm.call("AcceptEntry", vm.token(28))
    assert vm.call("WarnedOrAccepted", vm.token(28))
    assert not vm.call("WarnedOrAccepted", vm.token(29))
    vm.cell, vm.now = "second", 14.0
    assert not vm.call("WarnedOrAccepted", vm.token(28))
    assert vm.call("WarnedOrAccepted", vm.token(29))
    vm.now = 16.0
    assert not vm.call("WarnedOrAccepted", vm.token(29))
    vm.arrive([28, 29], 28)
    assert vm.shown == []
    assert vm.warned == {vm.token(28), vm.token(29)}


def test_acceptance_does_not_reserve_a_slot_across_engine_calls(controller):
    vm = Boundary(controller)
    vm.before_cell = lambda: vm.call("AcceptEntry", vm.token(29))
    vm.call("AcceptEntry", vm.token(28))
    vm.arrive([29, 28], 29)
    assert vm.shown == []
    assert vm.warned == {vm.token(28), vm.token(29)}


def test_pending_acceptance_covers_the_warned_handoff(controller):
    vm = Boundary(controller)
    token = vm.token(29)
    vm.call("AcceptEntry", token)
    coverage = []
    vm.before_add = lambda added: coverage.append(vm.call("WarnedOrAccepted", added))
    vm.arrive([29], 29)
    assert coverage == [True]
    assert vm.shown == []


@pytest.mark.parametrize("handoff", ["before_cell", "before_time"])
def test_arrival_during_replay_query_remains_warned(controller, handoff):
    vm = Boundary(controller)
    token = vm.token(29)
    vm.now = 20.0
    vm.call("AcceptEntry", token)
    vm.now = 21.0

    def arrive():
        vm.arrive([29], 29)
        vm.cell = "destination"

    setattr(vm, handoff, arrive)
    assert vm.call("WarnedOrAccepted", token)
    assert vm.warned == {token}
    assert vm.shown == []


@pytest.mark.parametrize("handoff", ["before_cell", "before_time"])
def test_loaded_generation_does_not_republish_old_acceptance(controller, handoff):
    vm = Boundary(controller)
    setattr(vm, handoff, vm.load)
    vm.call("AcceptEntry", vm.token(29))
    assert not vm.call("WarnedOrAccepted", vm.token(29))


@pytest.mark.parametrize("handoff", ["before_cell", "before_time"])
def test_loaded_generation_invalidates_in_flight_replay_query(controller, handoff):
    vm = Boundary(controller)
    vm.now = 20.0
    vm.call("AcceptEntry", vm.token(29))
    setattr(vm, handoff, vm.load)
    assert not vm.call("WarnedOrAccepted", vm.token(29))


@pytest.mark.parametrize("handoff", ["initial_token", "containing_token", "before_has"])
def test_loaded_generation_abandons_old_arrival(controller, handoff):
    vm = Boundary(controller)
    vm.call("AcceptEntry", vm.token(29))
    if handoff == "initial_token":
        vm.before_token = vm.load
    elif handoff == "containing_token":
        vm.before_token = lambda: setattr(vm, "before_token", vm.load)
    else:
        vm.before_has = vm.load
    vm.arrive([29], 29)
    assert vm.warned == set()
    assert vm.shown == []


def test_old_arrival_does_not_clear_new_generation_acceptance(controller):
    vm = Boundary(controller)
    vm.call("AcceptEntry", vm.token(29))

    def load_and_accept():
        vm.load()
        vm.call("AcceptEntry", vm.token(28))

    vm.after_add = load_and_accept
    vm.arrive([29], 29)
    assert vm.call("WarnedOrAccepted", vm.token(28))
    assert not vm.call("WarnedOrAccepted", vm.token(29))
    assert vm.warned == set()
    assert vm.shown == []
