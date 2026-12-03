"""Parse a Skyrim plugin (LE form 43 or SSE form 44) into groups and records, edit
subrecords, and write it back. Records that are not edited are written from their
original bytes, so only edited records change."""
import struct
import zlib

COMPRESSED = 0x00040000


class Record:
    def __init__(self, raw):
        self.raw = raw
        self.type = raw[:4].decode()
        self.flags, self.fid = struct.unpack_from("<II", raw, 8)
        body = raw[24:]
        if self.flags & COMPRESSED:
            body = zlib.decompress(body[4:])
        self.subs = list(_subrecords(body))
        self.dirty = False

    def get(self, tag):
        return next((d for t, d in self.subs if t == tag), None)

    def set(self, tag, data):
        self.subs = [(t, data if t == tag else d) for t, d in self.subs]
        self.dirty = True

    def text(self, tag, encoding="cp1252"):
        d = self.get(tag)
        return None if d is None else d.rstrip(b"\0").decode(encoding, "replace")

    def to_bytes(self):
        if not self.dirty:
            return self.raw
        body = b""
        for tag, data in self.subs:
            if len(data) > 0xFFFF:
                body += b"XXXX" + struct.pack("<HI", 4, len(data)) + tag + struct.pack("<H", 0)
            else:
                body += tag + struct.pack("<H", len(data))
            body += data
        if self.flags & COMPRESSED:
            body = struct.pack("<I", len(body)) + zlib.compress(body)
        return self.raw[:4] + struct.pack("<I", len(body)) + self.raw[8:24] + body


class Group:
    def __init__(self, header, children):
        self.header, self.children = header, children

    def to_bytes(self):
        inner = b"".join(c.to_bytes() for c in self.children)
        return self.header[:4] + struct.pack("<I", 24 + len(inner)) + self.header[8:24] + inner


def _subrecords(buf):
    i, big = 0, None
    while i + 6 <= len(buf):
        tag, size = buf[i:i + 4], struct.unpack_from("<H", buf, i + 4)[0]
        i += 6
        if tag == b"XXXX":
            big = struct.unpack_from("<I", buf, i)[0]
            i += size
            continue
        if big is not None:
            size, big = big, None
        yield tag, buf[i:i + size]
        i += size


def _parse(data, start, end):
    nodes, i = [], start
    while i < end:
        size, = struct.unpack_from("<I", data, i + 4)
        if data[i:i + 4] == b"GRUP":
            nodes.append(Group(data[i:i + 24], _parse(data, i + 24, i + size)))
            i += size
        else:
            nodes.append(Record(data[i:i + 24 + size]))
            i += 24 + size
    return nodes


class Plugin:
    def __init__(self, path):
        data = open(path, "rb").read()
        self.nodes = _parse(data, 0, len(data))
        self.header = self.nodes[0]
        self.masters = [d.rstrip(b"\0").decode("cp1252") for t, d in self.header.subs if t == b"MAST"]

    def records(self, nodes=None):
        for n in self.nodes if nodes is None else nodes:
            if isinstance(n, Group):
                yield from self.records(n.children)
            elif n is not self.header:
                yield n

    def save(self, path):
        with open(path, "wb") as f:
            for n in self.nodes:
                f.write(n.to_bytes())
