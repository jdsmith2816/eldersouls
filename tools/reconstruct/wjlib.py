"""Formats a Wabbajack 2.x install needs: WJ xxHash64 strings, Octodiff deltas, Skyrim BSAs (v104/v105)."""
import base64
import io
import os
import struct
import zlib

import lz4.frame
import xxhash


def long_path(p):
    p = os.path.abspath(str(p)).replace("/", "\\")
    return p if p.startswith("\\\\?\\") else "\\\\?\\" + p


def wj_hash_file(path):
    h = xxhash.xxh64()
    with open(long_path(path), "rb") as f:
        while chunk := f.read(1 << 22):
            h.update(chunk)
    return base64.b64encode(h.intdigest().to_bytes(8, "little")).decode()


def wj_hash_bytes(data):
    return base64.b64encode(xxhash.xxh64(data).intdigest().to_bytes(8, "little")).decode()


def _read_7bit_int(r):
    result = shift = 0
    while True:
        b = r.read(1)[0]
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result
        shift += 7


def octodiff_apply(basis, delta, out):
    """basis: seekable binary file; delta: bytes; out: writable binary file."""
    r = io.BytesIO(delta)
    if r.read(9) != b"OCTODELTA":
        raise ValueError("not an Octodiff delta")
    r.read(1)  # version
    r.read(_read_7bit_int(r))  # hash algorithm name
    (hash_len,) = struct.unpack("<i", r.read(4))
    r.read(hash_len)
    if r.read(3) != b">>>":
        raise ValueError("bad Octodiff metadata terminator")
    while True:
        cmd = r.read(1)
        if not cmd:
            return
        if cmd[0] == 0x60:
            start, length = struct.unpack("<qq", r.read(16))
            basis.seek(start)
            while length:
                chunk = basis.read(min(length, 1 << 22))
                if not chunk:
                    raise ValueError("Octodiff copy past end of basis")
                out.write(chunk)
                length -= len(chunk)
        elif cmd[0] == 0x80:
            (length,) = struct.unpack("<q", r.read(8))
            out.write(r.read(length))
        else:
            raise ValueError(f"unknown Octodiff command {cmd[0]:#x}")


F_DIRS, F_FILES, F_COMPRESSED, F_EMBED = 0x1, 0x2, 0x4, 0x100


class BsaReader:
    def __init__(self, path):
        self.f = open(long_path(path), "rb")
        magic, self.version, _, self.flags, nfolders, nfiles, _, names_len, _ = struct.unpack("<4sIIIIIIIH2x", self.f.read(36))
        if magic != b"BSA\0" or self.version not in (104, 105):
            raise ValueError(f"unsupported BSA {magic} v{self.version}")
        rec = "<QIIQ" if self.version == 105 else "<QII"
        size = struct.calcsize(rec)
        counts = [struct.unpack(rec, self.f.read(size))[1] for _ in range(nfolders)]
        entries = []
        for count in counts:
            folder = ""
            if self.flags & F_DIRS:
                n = self.f.read(1)[0]
                folder = self.f.read(n).rstrip(b"\0").decode("cp1252")
            for _ in range(count):
                _, fsize, off = struct.unpack("<QII", self.f.read(16))
                entries.append((folder, fsize, off))
        names = self.f.read(names_len).split(b"\0") if self.flags & F_FILES else None
        self.files = {}
        for i, (folder, fsize, off) in enumerate(entries):
            name = names[i].decode("cp1252") if names else f"{i}"
            path = f"{folder}\\{name}" if folder else name
            self.files[path.lower()] = (fsize, off)

    def read(self, path):
        fsize, off = self.files[path.lower().replace("/", "\\")]
        compressed = bool(self.flags & F_COMPRESSED) ^ bool(fsize & 0x40000000)
        size = fsize & 0x3FFFFFFF
        self.f.seek(off)
        if self.flags & F_EMBED:
            n = self.f.read(1)[0]
            self.f.read(n)
            size -= n + 1
        if not compressed:
            return self.f.read(size)
        (orig,) = struct.unpack("<I", self.f.read(4))
        data = self.f.read(size - 4)
        out = lz4.frame.decompress(data) if self.version == 105 else zlib.decompress(data)
        if len(out) != orig:
            raise ValueError(f"BSA decompressed size mismatch for {path}")
        return out

    def close(self):
        self.f.close()


def bsa_hash(path, is_folder):
    s = path.lower().replace("/", "\\")
    root, ext = (s, "") if is_folder else os.path.splitext(s)
    n = len(root)
    h = 0
    if n:
        h = ord(root[-1]) | ((ord(root[-2]) if n > 2 else 0) << 8) | (n << 16) | (ord(root[0]) << 24)
    h |= {".kf": 0x80, ".nif": 0x8000, ".dds": 0x8080, ".wav": 0x80000000}.get(ext, 0)
    h2 = 0
    for c in root[1:-2]:
        h2 = (h2 * 0x1003F + ord(c)) & 0xFFFFFFFF
    h3 = 0
    for c in ext:
        h3 = (h3 * 0x1003F + ord(c)) & 0xFFFFFFFF
    return h | (((h2 + h3) & 0xFFFFFFFF) << 32)


def write_bsa(out_path, state, files):
    """files: list of (path_in_bsa, abs_source_path, flip_compression). SSE v105 layout."""
    flags = state["ArchiveFlags"]
    folders = {}
    for path, src, flip in files:
        path = path.lower().replace("/", "\\")
        folder, _, name = path.rpartition("\\")
        folders.setdefault(folder, []).append((name, src, flip))
    order = sorted(folders, key=lambda d: bsa_hash(d, True))
    for d in order:
        folders[d].sort(key=lambda e: bsa_hash(e[0], False))
    nfiles = sum(len(v) for v in folders.values())
    folder_names_len = sum(len(d) + 1 for d in order)
    file_names_len = sum(len(e[0]) + 1 for v in folders.values() for e in v)

    header_size, folder_rec = 36, 24
    blocks_start = header_size + folder_rec * len(order)
    blocks_size = sum((1 + len(d) + 1 if flags & F_DIRS else 0) + 16 * len(folders[d]) for d in order)
    data_start = blocks_start + blocks_size + (file_names_len if flags & F_FILES else 0)

    with open(long_path(out_path), "w+b") as f:
        f.write(struct.pack("<4sIIIIIIIH2x", b"BSA\0", 105, 36, flags, len(order), nfiles,
                            folder_names_len, file_names_len, state["FileFlags"]))
        f.seek(data_start)
        records = {}
        for d in order:
            for name, src, flip in folders[d]:
                with open(long_path(src), "rb") as s:
                    raw = s.read()
                compressed = bool(flags & F_COMPRESSED) ^ flip
                payload = b""
                if flags & F_EMBED:
                    full = (f"{d}\\{name}" if d else name).encode("cp1252")
                    payload += bytes([len(full)]) + full
                payload += struct.pack("<I", len(raw)) + lz4.frame.compress(raw) if compressed else raw
                off = f.tell()
                f.write(payload)
                size = len(payload) | (0x40000000 if flip else 0)
                records[(d, name)] = (size, off)
        f.seek(header_size)
        pos = blocks_start
        for d in order:
            f.write(struct.pack("<QIIQ", bsa_hash(d, True), len(folders[d]), 0, pos + file_names_len))
            pos += (1 + len(d) + 1 if flags & F_DIRS else 0) + 16 * len(folders[d])
        for d in order:
            if flags & F_DIRS:
                enc = d.encode("cp1252") + b"\0"
                f.write(bytes([len(enc)]) + enc)
            for name, _, _ in folders[d]:
                size, off = records[(d, name)]
                f.write(struct.pack("<QII", bsa_hash(name, False), size, off))
        if flags & F_FILES:
            for d in order:
                for name, _, _ in folders[d]:
                    f.write(name.encode("cp1252") + b"\0")
