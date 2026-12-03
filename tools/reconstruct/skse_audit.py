"""Classify SKSE plugins by the Skyrim runtimes they declare support for.

SE-era plugins (built for 1.5.x) export only SKSEPlugin_Query. AE-era plugins export
SKSEPlugin_Version, a data block listing exact compatible runtimes and/or version
independence flags (Address Library, signatures, post-1.6.629 struct layouts).

usage: python skse_audit.py [FOLDER ...]   (default: every mod in the MO2 instance)
       python skse_audit.py --json OUT FOLDER ...
"""
import json
import os
import struct
import sys

import pefile

ADDRESS_LIBRARY = 1 << 0
SIGNATURES = 1 << 1
STRUCTS_POST_629 = 1 << 2
NO_STRUCT_USE = 1 << 0
ADDRESS_LIBRARY_V5 = 1 << 1
V5_CUTOFF = 1748217600  # 2025-05-26: SKSE treats newer builds as Address Library v5-ready


def runtime(v):
    return f"{v >> 24}.{(v >> 16) & 0xFF}.{(v >> 4) & 0xFFF}"


def classify(path):
    try:
        pe = pefile.PE(path, fast_load=True)
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_EXPORT"]])
    except pefile.PEFormatError:
        return None
    table = getattr(pe, "DIRECTORY_ENTRY_EXPORT", None)
    exports = {e.name.decode(): e for e in table.symbols if e.name} if table else {}
    if "SKSEPlugin_Load" not in exports:
        return None
    info = {"query": "SKSEPlugin_Query" in exports, "version_data": "SKSEPlugin_Version" in exports,
            "build_time": pe.FILE_HEADER.TimeDateStamp}
    if info["version_data"]:
        off = pe.get_offset_from_rva(exports["SKSEPlugin_Version"].address)
        raw = pe.__data__[off:off + 848]
        data_version, plugin_version = struct.unpack_from("<II", raw, 0)
        name = raw[8:264].split(b"\0")[0].decode("latin-1")
        ex, indep = struct.unpack_from("<II", raw, 772)  # after dataVersion, pluginVersion, name, author, supportEmail
        compat = [runtime(v) for v in struct.unpack_from("<16I", raw, 780) if v]
        info.update(name=name, address_library=bool(indep & ADDRESS_LIBRARY), signatures=bool(indep & SIGNATURES),
                    structs_post_629=bool(indep & STRUCTS_POST_629), no_struct_use=bool(ex & NO_STRUCT_USE),
                    address_library_v5=bool(ex & ADDRESS_LIBRARY_V5), compatible=compat)
    return info


def support(info):
    """Stops a plugin declares it can load on, following SKSE's PluginManager rules:
    1.5.97 (SKSE 2.0.x, SKSEPlugin_Query), 1.6.640 (SKSE 2.2.3), 1.6.1170 (SKSE 2.2.6),
    1.7.104 (SKSE 2.3.x, which also requires Address Library v5 readiness)."""
    def ae(target, v5):
        if not info["version_data"]:
            return False
        if target in info["compatible"]:
            return True
        independent = info["address_library"] or info["signatures"]
        if v5 and info["address_library"] and not info["address_library_v5"] and info["build_time"] < V5_CUTOFF:
            independent = False
        return independent and (info["structs_post_629"] or info["no_struct_use"])
    return {"1.5.97": info["query"], "1.6.640": ae("1.6.640", False), "1.6.1170": ae("1.6.1170", False),
            "1.7.104": ae("1.7.104", True)}


def scan(roots):
    out = []
    for root in roots:
        for dp, _, fs in os.walk(root):
            for f in fs:
                if f.lower().endswith(".dll"):
                    p = os.path.join(dp, f)
                    info = classify(p)
                    if info:
                        out.append({"path": p, "dll": f, **info, "supports": support(info)})
    return out


if __name__ == "__main__":
    args = sys.argv[1:]
    out_json = None
    if args[:1] == ["--json"]:
        out_json, args = args[1], args[2:]
    from paths import MO2
    rows = scan(args or [str(MO2 / "mods")])
    if out_json:
        json.dump(rows, open(out_json, "w"), indent=1)
    for r in rows:
        s = r["supports"]
        print(f"{'SE ' if s['1.5.97'] else '   '}{'640 ' if s['1.6.640'] else '    '}{'1170 ' if s['1.6.1170'] else '     '} {r['path']}")
