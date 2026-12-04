"""Read the object, property and variable declarations of a compiled Skyrim Papyrus script (.pex)."""
from __future__ import annotations

import struct

# Fixed argument counts per opcode; the -1 entries take a variable tail after their fixed arguments.
ARGS = [0, 3, 3, 3, 3, 3, 3, 3, 3, 3, 2, 2, 2, 2, 2, 3, 3, 3, 3, 3, 1, 2, 2, 3, 2, 3, 1, 3, 3, 3, 2, 2, 3, 3, 4, 4]
VARIADIC = {23, 24, 25}


class Reader:
    def __init__(self, data: bytes):
        self.data, self.pos = data, 0

    def take(self, fmt: str):
        values = struct.unpack_from(">" + fmt, self.data, self.pos)
        self.pos += struct.calcsize(">" + fmt)
        return values if len(values) != 1 else values[0]

    def wstring(self) -> str:
        size = self.take("H")
        value = self.data[self.pos:self.pos + size].decode("cp1252")
        self.pos += size
        return value


def read_pex(data: bytes) -> dict:
    """Return {object name: {"parent", "properties": {name: type}, "variables": {name: type}, "functions": set, "types": set,
    "calls": {(script, function)} called statically, "methods": {function} called on an object}}, names lower-cased."""
    r = Reader(data)
    if r.take("I") != 0xFA57C0DE:
        raise ValueError("Not a Skyrim pex file")
    r.take("BBHQ")
    for _ in range(3):
        r.wstring()
    strings = [r.wstring() for _ in range(r.take("H"))]
    s = lambda: strings[r.take("H")]
    if r.take("B"):
        r.take("Q")
        for _ in range(r.take("H")):
            r.take("HHHB")
            r.take(f"{r.take('H')}H")
    for _ in range(r.take("H")):
        r.take("HB")

    def value():
        kind = r.take("B")
        return {0: lambda: None, 1: s, 2: s, 3: lambda: r.take("i"), 4: lambda: r.take("f"), 5: lambda: r.take("B")}[kind]()

    types, calls, methods = set(), set(), set()

    def function():
        types.add(s())
        s()
        r.take("IB")
        for _ in range(r.take("H")):
            s()
            types.add(s())
        for _ in range(r.take("H")):
            s()
            types.add(s())
        for _ in range(r.take("H")):
            op = r.take("B")
            args = [value() for _ in range(ARGS[op])]
            if op == 23:  # callmethod: the first argument names the called function
                methods.add(args[0].lower())
            if op == 25:  # callstatic: the first two arguments name the called script and function
                types.add(args[0])
                calls.add((args[0].lower(), args[1].lower()))
            if op in VARIADIC:
                for _ in range(value()):
                    value()

    objects = {}
    for _ in range(r.take("H")):
        name = s()
        size = r.take("I")
        end = r.pos + size - 4
        parent = s()
        s()
        r.take("I")
        s()
        variables = {}
        for _ in range(r.take("H")):
            vname, vtype = s(), s()
            r.take("I")
            value()
            variables[vname.lower()] = vtype
        properties = {}
        for _ in range(r.take("H")):
            pname, ptype = s(), s()
            s()
            r.take("I")
            flags = r.take("B")
            if flags & 4:
                s()
            else:
                if flags & 1:
                    function()
                if flags & 2:
                    function()
            properties[pname.lower()] = ptype
        functions = set()
        for _ in range(r.take("H")):
            s()
            for _ in range(r.take("H")):
                functions.add(s().lower())
                function()
        objects[name.lower()] = {"parent": parent, "properties": properties, "variables": variables, "functions": functions,
                                 "types": {t.lower().removesuffix("[]") for t in types | set(variables.values()) | set(properties.values()) | {parent} if t},
                                 "calls": set(calls), "methods": set(methods)}
        r.pos = end
    return objects
