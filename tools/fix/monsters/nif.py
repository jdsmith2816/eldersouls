"""Preserve NIF blocks byte-for-byte except approved texture-set strings and block sizes."""
from __future__ import annotations

from dataclasses import dataclass
import struct


@dataclass
class Nif:
    header: bytes
    size_offset: int
    types: list[str]
    blocks: list[bytes]
    tail: bytes
    strings: list[str]


def parse(data: bytes) -> Nif:
    cursor = data.index(b"\n") + 1

    def number(fmt: str) -> int:
        nonlocal cursor
        value = struct.unpack_from("<" + fmt, data, cursor)[0]
        cursor += struct.calcsize("<" + fmt)
        return value

    def string(fmt: str = "I") -> str:
        nonlocal cursor
        size = number(fmt)
        value = data[cursor:cursor + size].decode("cp1252").rstrip("\0")
        cursor += size
        return value

    version, endian, user, count, stream = number("I"), number("B"), number("I"), number("I"), number("I")
    if (version, endian, user) != (0x14020007, 1, 12) or stream not in (83, 100):
        raise ValueError("Expected a Skyrim NIF envelope")
    for _ in range(3):
        string("B")
    types = [string() for _ in range(number("H"))]
    indices = [number("H") for _ in range(count)]
    size_offset = cursor
    sizes = [number("I") for _ in range(count)]
    string_count = number("I")
    number("I")
    strings = [string() for _ in range(string_count)]
    for _ in range(number("I")):
        number("I")
    header = data[:cursor]
    blocks = []
    for size in sizes:
        block = data[cursor:cursor + size]
        if len(block) != size:
            raise ValueError("Truncated NIF block")
        blocks.append(block)
        cursor += size
    tail = data[cursor:]
    roots = struct.unpack_from("<I", tail)[0]
    if len(tail) != 4 + roots * 4:
        raise ValueError("Unexpected NIF footer")
    return Nif(header, size_offset, [types[index] for index in indices], blocks, tail, strings)


def textures(block: bytes) -> list[str]:
    count = struct.unpack_from("<I", block)[0]
    cursor, values = 4, []
    for _ in range(count):
        size = struct.unpack_from("<I", block, cursor)[0]
        cursor += 4
        values.append(block[cursor:cursor + size].decode("cp1252"))
        cursor += size
    if cursor != len(block):
        raise ValueError("Unexpected BSShaderTextureSet payload")
    return values


def patch_textures(data: bytes, changes: list[dict]) -> bytes:
    nif = parse(data)
    changed = set()
    for change in changes:
        index = change["block"]
        if nif.types[index] != "BSShaderTextureSet":
            raise ValueError(f"Unexpected NIF block type at {index}")
        paths = textures(nif.blocks[index])
        slot = change["texture_slot"]
        if paths[slot] != change["old"]:
            raise ValueError(f"Texture input changed at block {index}, slot {slot}")
        paths[slot] = change["new"]
        encoded = [path.encode("cp1252") for path in paths]
        nif.blocks[index] = struct.pack("<I", len(encoded)) + b"".join(struct.pack("<I", len(path)) + path for path in encoded)
        changed.add(index)
    header = bytearray(nif.header)
    for index in changed:
        struct.pack_into("<I", header, nif.size_offset + index * 4, len(nif.blocks[index]))
    result = bytes(header) + b"".join(nif.blocks) + nif.tail
    written = parse(result)
    if written.blocks != nif.blocks or written.tail != nif.tail or written.strings != nif.strings:
        raise ValueError("NIF texture edit changed unrelated content")
    for change in changes:
        if textures(written.blocks[change["block"]])[change["texture_slot"]] != change["new"]:
            raise ValueError("NIF texture edit did not persist")
    return result
