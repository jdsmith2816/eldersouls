"""List records of a Skyrim plugin (LE form 43 or SSE form 44): masters, and every record's
type, FormID and EditorID. Used to compare substitute plugins against what the list needed.

usage: python esp_records.py PLUGIN
"""
import struct
import sys
import zlib

COMPRESSED = 0x00040000


def read_plugin(path):
    data = open(path, "rb").read()
    masters, records = [], []

    def subrecords(buf):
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
            if tag == b"TES4":
                masters.extend(s.rstrip(b"\0").decode("cp1252") for t, s in subrecords(body) if t == b"MAST")
            else:
                if flags & COMPRESSED:
                    body = zlib.decompress(body[4:])
                edid = next((s.rstrip(b"\0").decode("cp1252", "replace") for t, s in subrecords(body) if t == b"EDID"), "")
                records.append((tag.decode(), fid, edid))
            i += 24 + size

    walk(0, len(data))
    return masters, records


if __name__ == "__main__":
    masters, records = read_plugin(sys.argv[1])
    print("masters:", masters)
    own = [r for r in records if r[1] >> 24 == len(masters)]
    print(f"records: {len(records)} ({len(own)} new, {len(records) - len(own)} overrides)")
    for tag, fid, edid in records:
        print(f"{tag} {fid:08X} {edid}")
