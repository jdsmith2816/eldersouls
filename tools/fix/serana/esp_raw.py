"""Byte-level plugin tools: restore untouched records after a Mutagen rewrite, and diff two plugins by record.

usage: python esp_raw.py BEFORE.esp AFTER.esp   (prints added, removed and changed records as JSON)
Mutagen re-serializes every record it writes, which reorders or normalizes some subrecords of records a
repair never touched. restore() copies those records' original bytes back so only owned records change.
"""
from __future__ import annotations

import json
import struct
import sys
import zlib

COMPRESSED = 0x00040000


def records(path: str) -> tuple[list[str], dict]:
    data = open(path, "rb").read()
    masters, out = [], {}

    def walk(start, end):
        i = start
        while i < end:
            tag = data[i:i + 4]
            size, = struct.unpack_from("<I", data, i + 4)
            if tag == b"GRUP":
                walk(i + 24, i + size)
                i += size
                continue
            flags, fid = struct.unpack_from("<II", data, i + 8)
            body = data[i + 24:i + 24 + size]
            if flags & COMPRESSED:
                body = zlib.decompress(body[4:])
            if tag == b"TES4":
                j = 0
                while j < len(body):
                    st, ss = body[j:j + 4], struct.unpack_from("<H", body, j + 4)[0]
                    if st == b"MAST":
                        masters.append(body[j + 6:j + 6 + ss - 1].decode("cp1252"))
                    j += 6 + ss
            else:
                idx = fid >> 24
                owner = masters[idx] if idx < len(masters) else "<self>"
                out[(owner.casefold(), fid & 0xFFFFFF)] = (tag.decode(), flags & ~COMPRESSED, body)
            i += 24 + size

    walk(0, len(data))
    return masters, out


def _tree(data: bytes, start: int, end: int) -> list:
    nodes, i = [], start
    while i < end:
        size, = struct.unpack_from("<I", data, i + 4)
        if data[i:i + 4] == b"GRUP":
            nodes.append(("GRUP", data[i:i + 24], _tree(data, i + 24, i + size)))
            i += size
        else:
            nodes.append(("REC", data[i:i + 24 + size], None))
            i += 24 + size
    return nodes


def _raw_records(data: bytes, masters: list[str]) -> dict:
    out = {}

    def visit(nodes):
        for kind, blob, children in nodes:
            if kind == "GRUP":
                visit(children)
            elif blob[:4] != b"TES4":
                fid, = struct.unpack_from("<I", blob, 12)
                idx = fid >> 24
                out[((masters[idx] if idx < len(masters) else "<self>").casefold(), fid & 0xFFFFFF)] = blob

    visit(_tree(data, 0, len(data)))
    return out


def restore(original: str, rewritten: str, keep: set[tuple[str, int]]) -> list[str]:
    """Overwrite every record of `rewritten` that is not in `keep` with its bytes from `original`, in place."""
    mo, _ = records(original)
    mr, _ = records(rewritten)
    if [m.casefold() for m in mo] != [m.casefold() for m in mr]:
        raise ValueError("Master lists differ; original record bytes would reference the wrong masters")
    source = _raw_records(open(original, "rb").read(), mo)
    data = open(rewritten, "rb").read()
    restored = []

    def build(nodes) -> bytes:
        parts = []
        for kind, blob, children in nodes:
            if kind == "GRUP":
                body = build(children)
                parts.append(blob[:4] + struct.pack("<I", 24 + len(body)) + blob[8:24] + body)
                continue
            if blob[:4] != b"TES4":
                fid, = struct.unpack_from("<I", blob, 12)
                idx = fid >> 24
                key = ((mr[idx] if idx < len(mr) else "<self>").casefold(), fid & 0xFFFFFF)
                if key not in keep and key in source and source[key] != blob:
                    blob = source[key]
                    restored.append(f"{key[1]:06X}:{key[0]}")
            parts.append(blob)
        return b"".join(parts)

    open(rewritten, "wb").write(build(_tree(data, 0, len(data))))
    return restored


def subrecords(body: bytes) -> list[tuple[str, bytes]]:
    subs, i, big = [], 0, None
    while i + 6 <= len(body):
        tag, size = body[i:i + 4].decode("cp1252"), struct.unpack_from("<H", body, i + 4)[0]
        i += 6
        if tag == "XXXX":
            big = struct.unpack_from("<I", body, i)[0]
            i += size
            continue
        if big is not None:
            size, big = big, None
        subs.append((tag, body[i:i + size]))
        i += size
    return subs


def diff(before: str, after: str) -> dict:
    mb, rb = records(before)
    ma, ra = records(after)
    result = {"mastersBefore": mb, "mastersAfter": ma, "added": [], "removed": [], "changed": [], "sameBytes": 0}
    for key in sorted(set(rb) | set(ra)):
        name = f"{key[1]:06X}:{key[0]}"
        if key not in rb:
            result["added"].append(f"{name} {ra[key][0]}")
        elif key not in ra:
            result["removed"].append(f"{name} {rb[key][0]}")
        elif rb[key] == ra[key]:
            result["sameBytes"] += 1
        else:
            tb, fb, bb = rb[key]
            ta, fa, ba = ra[key]
            sb, sa = subrecords(bb), subrecords(ba)
            tags = sorted({t for t, _ in sb} ^ {t for t, _ in sa} | {t for (t, x), (u, y) in zip(sb, sa) if t != u or x != y})
            result["changed"].append({"record": f"{name} {tb}", "flags": [hex(fb), hex(fa)], "subrecords": tags})
    return result


if __name__ == "__main__":
    print(json.dumps(diff(sys.argv[1], sys.argv[2]), indent=1))
