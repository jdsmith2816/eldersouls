"""Canonicalize Skyrim PEX dictionary order and compiler metadata without changing code."""
from __future__ import annotations

import struct

from rom.script_edits import normalized_header
from serana.pex import ARGS, VARIADIC, Reader


def normalize(data: bytes) -> bytes:
    data = normalized_header(data)
    reader = Reader(data)
    reader.pos = 16
    for _ in range(3):
        reader.wstring()
    count = reader.take("H")
    table_start = reader.pos
    strings = [reader.wstring() for _ in range(count)]
    ordered = sorted(strings)
    indices = {text: index for index, text in enumerate(ordered)}
    output = bytearray(data)
    output[table_start:reader.pos] = b"".join(
        struct.pack(">H", len(text.encode("cp1252"))) + text.encode("cp1252") for text in ordered)

    def string() -> str:
        offset = reader.pos
        text = strings[reader.take("H")]
        struct.pack_into(">H", output, offset, indices[text])
        return text

    def records(parse) -> None:
        start = reader.pos + 2
        rows = []
        for _ in range(reader.take("H")):
            offset = reader.pos
            key = parse()
            rows.append((key, bytes(output[offset:reader.pos])))
        output[start:reader.pos] = b"".join(row for _, row in sorted(rows, key=lambda row: row[0]))

    def debug_function():
        key = (string(), string(), string(), reader.take("B"))
        reader.take(f"{reader.take('H')}H")
        return key

    if reader.take("B"):
        output[reader.pos:reader.pos + 8] = bytes(8)
        reader.take("Q")
        records(debug_function)

    def flag():
        name = string()
        reader.take("B")
        return name

    records(flag)

    def value():
        kind = reader.take("B")
        if kind in (1, 2):
            return string()
        if kind == 3:
            return reader.take("i")
        if kind == 4:
            return reader.take("f")
        if kind == 5:
            return reader.take("B")
        if kind != 0:
            raise ValueError(f"Unknown PEX value type: {kind}")
        return None

    def local():
        name = string()
        string()
        return name

    def function():
        string()
        string()
        reader.take("IB")
        # Parameter order is part of the call contract, unlike dictionary order.
        for _ in range(reader.take("H")):
            local()
        records(local)
        for _ in range(reader.take("H")):
            opcode = reader.take("B")
            for _ in range(ARGS[opcode]):
                value()
            if opcode in VARIADIC:
                for _ in range(value()):
                    value()

    def variable():
        name = string()
        string()
        reader.take("I")
        value()
        return name

    def prop():
        name = string()
        string()
        string()
        reader.take("I")
        flags = reader.take("B")
        if flags & 4:
            string()
        else:
            if flags & 1:
                function()
            if flags & 2:
                function()
        return name

    def named_function():
        name = string()
        function()
        return name

    def state():
        name = string()
        records(named_function)
        return name

    def obj():
        name = string()
        size = reader.take("I")
        end = reader.pos + size - 4
        string()
        string()
        reader.take("I")
        string()
        records(variable)
        records(prop)
        records(state)
        if reader.pos != end:
            raise ValueError(f"Unexpected PEX object layout: {name}")
        return name

    records(obj)
    if reader.pos != len(data) or len(output) != len(data):
        raise ValueError("The canonical PEX did not preserve the complete file layout")
    return bytes(output)
