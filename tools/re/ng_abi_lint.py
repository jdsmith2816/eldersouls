"""Check NG runtime-dependent base calls and conversions in plugins/*/src.

This is a lexical/type-tracking fallback, not a C++ compiler. libclang is not
installed in the project toolchain. Rules and method names come from the checked
out CommonLibSSE-NG headers, not a hand-maintained method-name blacklist.

Tracks explicit pointer/reference types, auto aliases, As<T>(), NG accessors,
smart-pointer get(), function returns and locally declared function parameters.
Checks direct calls, casts, initialization, assignment, return and arguments.
It does not instantiate templates or expand macros, or resolve declarations in
headers outside the scanned sources and the four NG actor/reference headers.
Use the NG accessors explicitly at those boundaries. It also rejects calls to
the NG methods in REPLACED, whose result differs from the game's on 1.6.1170,
and null VM arguments to relocated Papyrus natives identified by their signature.
--self-test runs fixtures.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
NG = ROOT / "plugins/extern/CommonLibSSE-NG/include/RE"
DERIVED = {"TESObjectREFR", "Actor", "Character", "PlayerCharacter"}
ACTORS = DERIVED - {"TESObjectREFR"}
HEADERS = {name: NG / name[0] / f"{name}.h" for name in DERIVED}
SKIP = {"const", "volatile", "inline", "static", "virtual", "constexpr", "explicit", "extern", "typename"}
NOT_TYPES = {"return", "if", "else", "while", "for", "switch", "case", "break", "continue", "throw", "delete", "new", "class", "struct", "namespace", "using", "public", "private", "protected"}
MASK = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|R"(?P<tag>[^ ()\\\t\r\n]{0,16})\([\s\S]*?\)(?P=tag)"|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')
TOKEN = re.compile(r"[A-Za-z_]\w*|\d[\w.]*|::|->|&&|\|\||==|!=|<=|>=|[^\s]")
# NG methods that disagree with the game on 1.6.1170: (receiver type, method) -> (replacement, why).
REPLACED = {
    ("TESQuest", "IsRunning"): (
        "PapyrusQuestRunning",
        "TESQuest::IsRunning is NG's !IsStopping() && !promoteTask, true for stopped quests; Papyrus "
        "Quest.IsRunning is enabled, no stage wait, no promote task (plugins/elder-souls-death/src/QuestRunning.h)",
    ),
}


@dataclass(frozen=True)
class Rule:
    base: str
    accessor: str
    owners: frozenset[str]
    methods: frozenset[str]
    source: str


@dataclass(frozen=True)
class Hit:
    offset: int
    accessor: str
    reason: str


def clean(text: str) -> str:
    return MASK.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), text)


def normalize(name: str) -> str:
    return re.sub(r"\b(?:RE::|const\b|volatile\b)|\s+", "", name).rstrip("*&")


class Tokens:
    def __init__(self, text: str):
        self.text = clean(text)
        matches = list(TOKEN.finditer(self.text))
        self.words = [m[0] for m in matches]
        self.offsets = [m.start() for m in matches]
        self.pairs: dict[int, int] = {}
        stack: list[int] = []
        for i, word in enumerate(self.words):
            if word in {"(", "[", "{"}:
                stack.append(i)
            elif word in {")", "]", "}"} and stack:
                start = stack.pop()
                self.pairs[start] = i
                self.pairs[i] = start

    def type_at(self, i: int) -> tuple[str, int]:
        w = self.words
        start = i
        while i < len(w) and w[i] in SKIP:
            i += 1
        if i >= len(w) or w[i] in NOT_TYPES or not re.fullmatch(r"[A-Za-z_]\w*", w[i]):
            return "", start
        name_start = i
        i += 1
        while i + 1 < len(w) and w[i] == "::":
            i += 2
        if i < len(w) and w[i] == "<":
            depth = 1
            i += 1
            while i < len(w) and depth:
                depth += (w[i] == "<") - (w[i] == ">")
                i += 1
        end = i
        while i < len(w) and w[i] in {"const", "volatile", "*", "&", "&&"}:
            i += 1
        return normalize("".join(w[name_start:end])), i

    def parts(self, start: int, end: int) -> list[tuple[int, int]]:
        result = []
        part = start
        angle = 0
        i = start
        while i < end:
            word = self.words[i]
            if word in {"(", "[", "{"} and i in self.pairs:
                i = self.pairs[i]
            elif word == "<":
                angle += 1
            elif word == ">" and angle:
                angle -= 1
            elif word == "," and not angle:
                result.append((part, i))
                part = i + 1
            i += 1
        if part < end:
            result.append((part, end))
        return result

    def expression_start(self, end: int) -> int:
        """Start of a postfix receiver ending at end (exclusive)."""
        w = self.words
        i = end - 1
        if i < 0:
            return end
        if w[i] in {")", "]"} and i in self.pairs:
            i = self.pairs[i]
            if i and (w[i - 1].isidentifier() or w[i - 1] == ">"):
                i = self.expression_start(i)
        elif w[i] == ">":
            depth = 1
            i -= 1
            while i >= 0 and depth:
                depth += (w[i] == ">") - (w[i] == "<")
                i -= 1
        while i >= 2 and w[i - 1] in {"::", "->", "."}:
            i = self.expression_start(i - 1)
        return max(i, 0)


def class_body(text: str, name: str) -> tuple[Tokens, int, int]:
    t = Tokens(text)
    w = t.words
    for i in range(len(w) - 2):
        if w[i] in {"class", "struct"} and w[i + 1] == name:
            j = i + 2
            while j < len(w) and w[j] not in {"{", ";"}:
                j += 1
            if j < len(w) and w[j] == "{":
                return t, j + 1, t.pairs[j]
    raise ValueError(f"Cannot find class definition for {name}")


def declared_methods(text: str, name: str) -> dict[str, bool]:
    t, start, end = class_body(text, name)
    result = {}
    statement = start
    i = start
    while i < end:
        word = t.words[i]
        if word == "{" and i in t.pairs:
            i = t.pairs[i]
            statement = i + 1
        elif word == ";":
            statement = i + 1
        elif word == "(" and i and t.words[i - 1].isidentifier():
            method = t.words[i - 1]
            prefix = t.words[statement:i - 1]
            if method != name and "~" not in prefix and method not in {"static_assert", "noexcept", "decltype"}:
                closing = t.pairs.get(i, i)
                result[method] = "virtual" in prefix or "override" in t.words[closing + 1:closing + 4]
            i = t.pairs.get(i, i)
        i += 1
    return result


def load_rules() -> tuple[list[Rule], dict[str, set[str]], list[str]]:
    rules = []
    shadows = {}
    header_texts = []
    for owner in sorted(DERIVED):
        path = HEADERS[owner]
        text = path.read_text(encoding="utf-8")
        header_texts.append(text)
        shadows[owner] = {m for m, virtual in declared_methods(text, owner).items() if not virtual}
        candidates = re.findall(r"RUNTIME_(?:CAST_ACCESSOR_VERSIONED|DATA_ACCESSOR_VERSIONED_OPTIONAL_EX)\(\s*(.+?),\s*(As\w+)\s*,", clean(text))
        candidates += re.findall(r"inline\s+([\w:]+\s*<[^>]+>)\s*\*\s*(As\w+)\s*\(\s*\)\s*noexcept", clean(text))
        for base, accessor in candidates:
            base = normalize(base)
            header_name = base.split("<")[0]
            base_path = NG / header_name[0] / f"{header_name}.h"
            if header_name in {"BSTEventSink", "BSTEventSource"}:
                base_path = NG / "B/BSTEvent.h"
            methods = set(declared_methods(base_path.read_text(encoding="utf-8"), header_name))
            if base == "ActorState":
                methods.update(declared_methods((NG / "I/IMovementState.h").read_text(encoding="utf-8"), "IMovementState"))
            owners = ACTORS if owner == "Actor" else {owner}
            declaration = clean(text).index(accessor)
            source = f"{path.relative_to(ROOT).as_posix()}:{text[:declaration].count(chr(10)) + 1}"
            rules.append(Rule(base, accessor, frozenset(owners), frozenset(methods), source))
            if base == "ActorState":
                for parent in ("IMovementState", "IMovementInterface"):
                    rules.append(Rule(parent, accessor, frozenset(owners), frozenset(), source))
    shadows["Character"].update(shadows["Actor"])
    shadows["PlayerCharacter"].update(shadows["Character"])
    return rules, shadows, header_texts


@dataclass
class Binding:
    name: str
    type: str
    position: int
    end: int
    initializer: tuple[int, int] | None = None


class Scanner:
    def __init__(self, text: str, rules: list[Rule], shadows: dict[str, set[str]], declarations: str = ""):
        self.t = Tokens(text)
        self.rules = rules
        self.shadows = shadows
        self.bindings: list[Binding] = []
        self.functions: dict[str, list[tuple[str, list[str]]]] = {}
        self.returns: list[tuple[int, int, str]] = []
        self.fields: dict[tuple[str, str], str] = {}
        self.aliases: dict[str, str] = {}
        self.function_aliases: dict[str, tuple[str, list[str]]] = {}
        self.hits: set[Hit] = set()
        self.collect(Tokens(declarations), external=True)
        self.collect(self.t)

    def collect(self, t: Tokens, external: bool = False) -> None:
        w = t.words
        scopes = [(0, len(w))]
        scopes += [(i, j) for i, j in t.pairs.items() if i < j and w[i] == "{"]
        classes = {}
        for i in range(len(w) - 3):
            if w[i] in {"class", "struct"} and w[i + 1].isidentifier():
                opening = i + 2
                while opening < len(w) and w[opening] not in {"{", ";", "(", ">", ","}:
                    opening += 1
                if opening < len(w) and w[opening] == "{":
                    classes[opening] = w[i + 1]
            if w[i] == "using" and w[i + 2] == "=":
                target, end = t.type_at(i + 3)
                if end < len(w) and w[end] == "(" and end in t.pairs:
                    self.function_aliases[w[i + 1]] = (
                        target, [t.type_at(a)[0] for a, _ in t.parts(end + 1, t.pairs[end])]
                    )
                elif end < len(w) and w[end] == ";":
                    self.aliases[w[i + 1]] = target
        for i in range(len(w)):
            if i and w[i - 1] in {"::", "->", "."}:
                continue
            typ, j = t.type_at(i)
            if not typ or j + 1 >= len(w) or not w[j].isidentifier():
                continue
            name = w[j]
            following = w[j + 1]
            if following == "(" and j + 1 in t.pairs:
                close = t.pairs[j + 1]
                after = close + 1
                while after < len(w) and w[after] in {"const", "noexcept", "override", "final"}:
                    after += 1
                if after >= len(w) or w[after] not in {"{", ";", "="}:
                    continue
                params = t.parts(j + 2, close)
                if not external and len(params) == 1 and params[0][1] - params[0][0] == 1:
                    a, b = params[0]
                    if self.binding(w[a], i):
                        _, scope_end = max((s for s in scopes if s[0] <= i < s[1]), key=lambda s: s[0])
                        self.bindings.append(Binding(name, typ, i, scope_end, (a, b)))
                        continue
                types = [t.type_at(a)[0] for a, _ in params]
                signature = (typ, types)
                if signature not in self.functions.setdefault(name, []):
                    self.functions[name].append(signature)
                if not external and w[after] == "{":
                    end = t.pairs[after]
                    self.returns.append((after, end, typ))
                    for a, b in params:
                        param_type, k = t.type_at(a)
                        if k < b and w[k].isidentifier():
                            self.bindings.append(Binding(w[k], param_type, a, end))
                continue
            if following not in {"=", ";", ",", ")", "{", "["}:
                continue
            scope_start, scope_end = max((s for s in scopes if s[0] <= i < s[1]), key=lambda s: s[0])
            if scope_start in classes:
                self.fields[classes[scope_start], name] = typ
            callable_type = re.fullmatch(r"(?:REL::Relocation|std::function)<(.+)>", typ)
            alias = callable_type[1] if callable_type else typ
            if alias in self.function_aliases:
                self.functions.setdefault(name, []).append(self.function_aliases[alias])
            if external:
                continue
            # Bind typed lambda parameters to their body, not the enclosing scope.
            if following in {",", ")"}:
                parameters = [(a, b) for a, b in t.pairs.items() if a < i < b and w[a] == "("]
                if parameters:
                    _, close = max(parameters)
                    body = close + 1
                    while body < len(w) and w[body] in {"mutable", "const", "noexcept"}:
                        body += 1
                    if body < len(w) and w[body] == "{":
                        self.bindings.append(Binding(name, typ, i, t.pairs[body]))
                continue
            _, scope_end = max((s for s in scopes if s[0] <= i < s[1]), key=lambda s: s[0])
            initializer = None
            if following == "=":
                end = j + 2
                while end < len(w) and w[end] not in {";", ","}:
                    if w[end] in {"(", "[", "{"} and end in t.pairs:
                        end = t.pairs[end]
                    end += 1
                initializer = (j + 2, end)
            elif following == "{" and j + 1 in t.pairs:
                initializer = (j + 2, t.pairs[j + 1])
            self.bindings.append(Binding(name, typ, i, scope_end, initializer))

    def binding(self, name: str, position: int) -> Binding | None:
        found = [b for b in self.bindings if b.name == name and b.position <= position < b.end]
        return max(found, key=lambda b: b.position) if found else None

    def canonical(self, typ: str) -> str:
        seen = set()
        while typ in self.aliases and typ not in seen:
            seen.add(typ)
            typ = self.aliases[typ]
        return typ

    def infer(self, start: int, end: int, depth: int = 0) -> str:
        if depth > 12 or start >= end:
            return ""
        w = self.t.words
        while start < end and w[start] in {"*", "&", "+"}:
            start += 1
        while start < end and w[start] == "(" and self.t.pairs.get(start) == end - 1:
            start += 1
            end -= 1
        if start >= end:
            return ""
        if end - start == 1:
            binding = self.binding(w[start], start)
            if binding:
                if binding.type == "auto" and binding.initializer:
                    return self.infer(*binding.initializer, depth + 1)
                return self.canonical(binding.type)
            return ""
        expression = "".join(w[start:end])
        cast = re.fullmatch(r"(?:static_cast|reinterpret_cast|const_cast)<(.+)>\((.*)\)", expression)
        if cast:
            return self.canonical(self.t.type_at(start + 2)[0])
        as_type = re.search(r"(?:->|\.)As<(.+)>\(\)$", expression)
        if as_type:
            return normalize(as_type[1])
        lookup = re.fullmatch(r".*\bLookupBy\w+<(.+?)>\(.*\)", expression)
        if lookup:
            return normalize(lookup[1])
        if w[end - 1] == ")" and end - 1 in self.t.pairs:
            opening = self.t.pairs[end - 1]
            name_at = opening - 1
            if name_at >= start and w[name_at].isidentifier():
                name = w[name_at]
                for rule in self.rules:
                    if name == rule.accessor:
                        return rule.base
                if name == "GetSingleton" and "PlayerCharacter" in w[start:name_at]:
                    return "PlayerCharacter"
                if name == "get" and name_at >= start + 2:
                    receiver = self.infer(start, name_at - 1, depth + 1)
                    if receiver in {"ActorHandle", "ObjectRefHandle"}:
                        return "Actor" if receiver == "ActorHandle" else "TESObjectREFR"
                    smart = re.fullmatch(r"(?:NiPointer|BSTSmartPointer|BSPointerHandle)<(.+)>", receiver)
                    return smart[1] if smart else receiver
                returns = {r for r, _ in self.functions.get(name, [])}
                if len(returns) == 1:
                    return returns.pop()
        if end - start >= 3 and w[end - 2] in {".", "->"}:
            receiver = self.infer(start, end - 2, depth + 1)
            return self.canonical(self.fields.get((receiver, w[end - 1]), ""))
        return ""

    def conversion(self, start: int, end: int, destination: str, reason: str) -> None:
        source = self.infer(start, end)
        destination = self.canonical(destination)
        for rule in self.rules:
            if destination == rule.base and source in rule.owners:
                self.hits.add(Hit(self.t.offsets[start], rule.accessor, reason))

    def null_vm_calls(self) -> None:
        t, w = self.t, self.t.words
        scopes = [(i, j) for i, j in t.pairs.items() if i < j and w[i] == "{"]
        aliases = []
        for i in range(len(w) - 3):
            if w[i] != "using" or w[i + 2] != "=":
                continue
            end = i + 3
            while end < len(w) and w[end] != ";":
                end += 1
            scope_end = min((b for a, b in scopes if a < i < b), default=len(w))
            aliases.append((w[i + 1], i, scope_end, "".join(w[i + 3:end])))

        def expand(typ: str, position: int) -> str:
            visible = {name: value for name, start, end, value in aliases if start < position < end}
            for _ in range(len(visible) + 1):
                result = re.sub(r"\b[A-Za-z_]\w*\b", lambda m: visible.get(m[0], m[0]), typ)
                if result == typ:
                    break
                typ = result
            return typ

        native_bindings = set()
        for binding in self.bindings:
            relocation = re.fullmatch(r"REL::Relocation<(.+)>", binding.type)
            if not relocation:
                continue
            signature = expand(relocation[1], binding.position).replace("(*)", "")
            parameters = re.search(r"\(([^,()]*)[,)]", signature)
            if parameters and normalize(parameters[1]) in {
                "BSScript::IVirtualMachine", "BSScript::Internal::VirtualMachine",
            }:
                native_bindings.add(binding.position)
        for i in range(len(w) - 2):
            if not w[i].isidentifier() or w[i + 1] != "(" or i + 1 not in t.pairs:
                continue
            binding = self.binding(w[i], i)
            if not binding or binding.position not in native_bindings:
                continue
            args = t.parts(i + 2, t.pairs[i + 1])
            if not args:
                continue
            argument = "".join(w[args[0][0]:args[0][1]])
            argument = re.sub(r"(?:static_cast|reinterpret_cast|const_cast)<[^>]+>", "", argument)
            argument = re.sub(r"\([^()]*\*[^()]*\)", "", argument).strip("()")
            if argument in {"nullptr", "NULL", "0", "0L", "0U", "0UL", "0x0", "{}"}:
                self.hits.add(Hit(
                    t.offsets[args[0][0]], "RE::BSScript::Internal::VirtualMachine::GetSingleton",
                    "null VM argument to relocated Papyrus native",
                ))

    def scan(self) -> list[Hit]:
        w = self.t.words
        self.null_vm_calls()
        for binding in self.bindings:
            if binding.initializer:
                self.conversion(*binding.initializer, binding.type, f"initialization of {binding.type}")
        for i, word in enumerate(w):
            if word in {"static_cast", "reinterpret_cast", "const_cast"} and i + 1 < len(w) and w[i + 1] == "<":
                destination, end = self.t.type_at(i + 2)
                if end + 1 < len(w) and w[end] == ">" and w[end + 1] == "(":
                    self.conversion(end + 2, self.t.pairs[end + 1], destination, f"{word} to {destination}")
            if word == "=" and i and w[i - 1].isidentifier():
                binding = self.binding(w[i - 1], i)
                if binding:
                    end = i + 1
                    while end < len(w) and w[end] != ";":
                        if w[end] in {"(", "[", "{"} and end in self.t.pairs:
                            end = self.t.pairs[end]
                        end += 1
                    self.conversion(i + 1, end, binding.type, f"assignment to {binding.type}")
            if word == "return":
                functions = [(a, b, r) for a, b, r in self.returns if a < i < b]
                if functions:
                    _, _, destination = max(functions)
                    end = i + 1
                    while end < len(w) and w[end] != ";":
                        if w[end] in {"(", "[", "{"} and end in self.t.pairs:
                            end = self.t.pairs[end]
                        end += 1
                    self.conversion(i + 1, end, destination, f"return as {destination}")
            opening = i + 1
            template = ""
            if opening < len(w) and w[opening] == "<":
                template, after = self.t.type_at(opening + 1)
                if after < len(w) and w[after] == ">":
                    opening = after + 1
            if not word.isidentifier() or opening >= len(w) or w[opening] != "(" or opening not in self.t.pairs:
                continue
            close = self.t.pairs[opening]
            args = self.t.parts(opening + 1, close)
            receiver = ""
            qualified = i
            while qualified >= 2 and w[qualified - 1] == "::":
                qualified -= 2
            if qualified >= 2 and w[qualified - 1] in {"->", "."}:
                start = self.t.expression_start(qualified - 1)
                receiver = self.infer(start, qualified - 1)
                smart = re.fullmatch(r"(?:NiPointer|BSTSmartPointer)<(.+)>", receiver)
                if smart:
                    receiver = smart[1]
                if (receiver, word) in REPLACED:
                    replacement, why = REPLACED[receiver, word]
                    self.hits.add(Hit(self.t.offsets[i], replacement, why))
                for rule in self.rules:
                    event = re.fullmatch(r"BSTEvent(?:Source|Sink)<(.+)>", rule.base)
                    if event:
                        selected = template or (self.infer(*args[0]) if args else "")
                        sink = re.fullmatch(r"BSTEventSink<(.+)>", selected)
                        if sink:
                            selected = sink[1]
                        if selected and selected != event[1]:
                            continue
                    if receiver in rule.owners and word in rule.methods:
                        if qualified != i or word not in self.shadows.get(receiver, set()):
                            self.hits.add(Hit(self.t.offsets[i], rule.accessor, f"{receiver}::{word} requires runtime-relative base"))
            signatures = [(r, [self.canonical(t) for t in p]) for r, p in self.functions.get(word, []) if len(p) == len(args)]
            # An exact derived overload does not convert its argument to a base.
            actual = [self.infer(a, b) for a, b in args]
            exact = [p for _, p in signatures if p == actual]
            if not exact:
                for _, parameters in signatures:
                    for (a, b), destination in zip(args, parameters):
                        self.conversion(a, b, destination, f"argument to {word} as {destination}")
        # Initialization and assignment can describe the same source expression.
        unique = {(h.offset, h.accessor): h for h in sorted(self.hits, key=lambda h: h.reason)}
        return sorted(unique.values(), key=lambda h: (h.offset, h.accessor))


def source_files(paths: list[str]) -> list[Path]:
    roots = [Path(p) for p in paths] if paths else sorted((ROOT / "plugins").glob("*/src"))
    files = set()
    for path in roots:
        if path.is_file():
            files.add(path.resolve())
        elif path.is_dir():
            if (path / "src").is_dir():
                path /= "src"
            files.update(p.resolve() for p in path.rglob("*") if p.suffix in {".cpp", ".h", ".hpp", ".cc", ".cxx"})
        else:
            raise ValueError(f"No source path: {path}")
    return sorted(p for p in files if not p.is_relative_to(ROOT / "plugins/extern"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("paths", nargs="*", help="plugin directories, source directories or files; default all plugins/*/src")
    parser.add_argument("--list-bases", action="store_true", help="print header-derived base/accessor rules")
    parser.add_argument("--self-test", action="store_true", help="run true/false-positive fixtures")
    args = parser.parse_args(argv)
    if args.self_test:
        suite = unittest.defaultTestLoader.discover(str(Path(__file__).parent), pattern="test_ng_abi_lint.py")
        return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1
    rules, shadows, headers = load_rules()
    if args.list_bases:
        for rule in rules:
            print(f"{rule.base}: {rule.accessor}() [{rule.source}]")
        return 0
    try:
        files = source_files(args.paths)
    except ValueError as error:
        parser.error(str(error))
    texts = {path: path.read_text(encoding="utf-8-sig") for path in files}
    declarations = "\n".join(headers + list(texts.values()))
    count = 0
    for path, text in texts.items():
        for hit in Scanner(text, rules, shadows, declarations).scan():
            line = text[:hit.offset].count("\n") + 1
            display = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
            print(f"{display.as_posix()}:{line}: {hit.reason}; use {hit.accessor}()")
            count += 1
    print(f"NG ABI lint (text): {len(files)} source files, {count} hits")
    return 1 if count else 0


if __name__ == "__main__":
    sys.exit(main())
