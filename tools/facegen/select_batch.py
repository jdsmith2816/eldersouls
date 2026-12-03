"""Select an audited race/sex batch through CK's native actor ListView messages.

UI Automation hangs on CKPE's skinned controls. This uses the documented native
ListView messages to read displayed columns and select rows. It never exports or
changes records; send Ctrl+F4 to the Object Window after inspecting the selection.
"""
from __future__ import annotations

import argparse
from collections import Counter
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import ROOT


class LVITEM(ctypes.Structure):
    _fields_ = [("mask", wintypes.UINT), ("iItem", ctypes.c_int), ("iSubItem", ctypes.c_int),
                ("state", wintypes.UINT), ("stateMask", wintypes.UINT), ("pszText", ctypes.c_void_p),
                ("cchTextMax", ctypes.c_int), ("iImage", ctypes.c_int), ("lParam", ctypes.c_ssize_t),
                ("iIndent", ctypes.c_int), ("iGroupId", ctypes.c_int), ("cColumns", wintypes.UINT),
                ("puColumns", ctypes.c_void_p), ("piColFmt", ctypes.c_void_p), ("iGroup", ctypes.c_int)]


class HDITEM(ctypes.Structure):
    _fields_ = [("mask", wintypes.UINT), ("cxy", ctypes.c_int), ("pszText", ctypes.c_void_p),
                ("hbm", ctypes.c_void_p), ("cchTextMax", ctypes.c_int), ("fmt", ctypes.c_int),
                ("lParam", ctypes.c_ssize_t), ("iImage", ctypes.c_int), ("iOrder", ctypes.c_int),
                ("type", wintypes.UINT), ("pvFilter", ctypes.c_void_p), ("state", wintypes.UINT)]


class LVFINDINFO(ctypes.Structure):
    _fields_ = [("flags", wintypes.UINT), ("psz", ctypes.c_void_p),
                ("lParam", ctypes.c_ssize_t), ("pt", wintypes.POINT), ("vkDirection", wintypes.UINT)]


class TVITEM(ctypes.Structure):
    _fields_ = [("mask", wintypes.UINT), ("hItem", wintypes.HANDLE),
                ("state", wintypes.UINT), ("stateMask", wintypes.UINT),
                ("pszText", ctypes.c_void_p), ("cchTextMax", ctypes.c_int),
                ("iImage", ctypes.c_int), ("iSelectedImage", ctypes.c_int),
                ("cChildren", ctypes.c_int), ("lParam", ctypes.c_ssize_t)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("window", type=int, help="The CK Object Window HWND")
    parser.add_argument("--race")
    parser.add_argument("--races", nargs="+", help="Merge audited races of one sex, up to 500 targets")
    parser.add_argument("--sex", choices=["female", "male"])
    parser.add_argument("--pass-name", choices=["adult", "children", "astrid"], default="adult")
    parser.add_argument("--edid", action="append", help="Limit a diagnostic batch to these exact audited EditorIDs")
    parser.add_argument("--form-key", action="append", help="Select exact audited origin keys, including mixed-sex batches")
    parser.add_argument("--focus", action="store_true", help="Focus the actor list; this can activate CK")
    args = parser.parse_args()
    if args.races and (args.race or (args.sex is None and not args.form_key)):
        parser.error("--races requires --sex or exact --form-key targets and cannot be combined with --race")
    races = args.races or ([args.race] if args.race else [])
    u = ctypes.WinDLL("user32", use_last_error=True)
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    u.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
    u.SendMessageW.restype = ctypes.c_ssize_t
    u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    u.SetFocus.argtypes = [wintypes.HWND]
    u.SetFocus.restype = wintypes.HWND
    u.GetFocus.restype = wintypes.HWND
    k.GetCurrentThreadId.restype = wintypes.DWORD
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.OpenProcess.restype = wintypes.HANDLE
    k.VirtualAllocEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD, wintypes.DWORD]
    k.VirtualAllocEx.restype = ctypes.c_void_p
    k.VirtualFreeEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD]
    k.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
    k.WriteProcessMemory.argtypes = k.ReadProcessMemory.argtypes
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    children = []
    trees = []
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback
    def visit(hwnd, _):
        name = ctypes.create_unicode_buffer(256)
        u.GetClassNameW(hwnd, name, len(name))
        if name.value == "SysListView32": children.append(hwnd)
        if name.value == "SysTreeView32": trees.append(hwnd)
        return True

    u.EnumChildWindows(args.window, visit, 0)
    if len(children) != 1:
        raise SystemExit(f"Expected one actor ListView, found {len(children)}")
    view = children[0]
    pid = wintypes.DWORD()
    u.GetWindowThreadProcessId(view, ctypes.byref(pid))
    process = k.OpenProcess(0x38 | 0x1000, False, pid.value)
    if not process: raise ctypes.WinError(ctypes.get_last_error())
    remote = k.VirtualAllocEx(process, None, 8192, 0x3000, 4)
    if not remote:
        k.CloseHandle(process)
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        def exchange(message, index, item, target):
            if not k.WriteProcessMemory(process, remote, ctypes.byref(item), ctypes.sizeof(item), None):
                raise ctypes.WinError(ctypes.get_last_error())
            u.SendMessageW(target, message, index, remote)
            buffer = ctypes.create_unicode_buffer(2048)
            if not k.ReadProcessMemory(process, remote + 1024, buffer, ctypes.sizeof(buffer), None):
                raise ctypes.WinError(ctypes.get_last_error())
            return buffer.value

        if races:
            if len(trees) != 1:
                raise SystemExit(f"Expected one category TreeView, found {len(trees)}")
            tree = trees[0]

            def siblings(parent):
                node = u.SendMessageW(tree, 0x110A, 4 if parent else 0, parent)
                while node:
                    label = exchange(0x113E, 0, TVITEM(mask=1, hItem=node,
                                     pszText=remote + 1024, cchTextMax=2048), tree)
                    yield node, label
                    node = u.SendMessageW(tree, 0x110A, 1, node)

            parent = 0
            category = ("actors", "Actor", "actor")
            if len(races) == 1:
                category += (races[0],) + ((args.sex.capitalize(),) if args.sex else ())
            for label in category:
                matches = [node for node, text in siblings(parent) if text.casefold() == label.casefold()]
                if len(matches) != 1:
                    raise SystemExit(f"Expected one category {label!r}, found {len(matches)}")
                parent = matches[0]
                u.SendMessageW(tree, 0x1102, 2, parent)
            u.SendMessageW(tree, 0x110B, 9, parent)
            if u.SendMessageW(tree, 0x110A, 9, 0) != parent:
                raise SystemExit("The race category did not become selected.")

        header = u.SendMessageW(view, 0x101F, 0, 0)
        column_count = u.SendMessageW(header, 0x1200, 0, 0)
        columns = [exchange(0x120B, col, HDITEM(mask=2, pszText=remote + 1024, cchTextMax=2048), header)
                   for col in range(column_count)]
        count = u.SendMessageW(view, 0x1004, 0, 0)
        print(json.dumps({"window": args.window, "view": view, "rows": count, "columns": columns}))
        if not races: return
        for label in ["Editor ID", "Form ID", "Race", "Female"]:
            if label not in columns: raise SystemExit(f"Missing actor column: {label}")
        index = {label: columns.index(label) for label in ["Editor ID", "Form ID", "Race", "Female"]}
        column_rect = wintypes.RECT()
        k.WriteProcessMemory(process, remote, ctypes.byref(column_rect), ctypes.sizeof(column_rect), None)
        if not u.SendMessageW(header, 0x1207, index["Editor ID"], remote):
            raise SystemExit("The Editor ID header column has no clickable rectangle.")
        k.ReadProcessMemory(process, remote, ctypes.byref(column_rect), ctypes.sizeof(column_rect), None)
        click_point = ((column_rect.top + column_rect.bottom) // 2 << 16) | ((column_rect.left + column_rect.right) // 2)
        u.SendMessageW(header, 0x0201, 1, click_point)
        u.SendMessageW(header, 0x0202, 0, click_point)
        displayed_ids = [exchange(0x1073, row, LVITEM(iSubItem=index["Editor ID"],
                         pszText=remote + 1024, cchTextMax=2048), view).casefold() for row in range(count)]
        if displayed_ids not in (sorted(displayed_ids), sorted(displayed_ids, reverse=True)):
            raise SystemExit("The Editor ID column did not sort the displayed actors.")
        stem = {"adult": "SynthNPCsWithFaces", "children": "FaceGenChildren", "astrid": "FaceGenAstridEnd"}[args.pass_name]
        state = ROOT / ".scratch" / "facegen"
        targets = json.loads((state / (stem + "-targets.json")).read_text())
        targets = [t for t in targets if t["race"] in races and (args.sex is None or t["sex"] == args.sex)]
        if not targets: raise SystemExit("The audited batch is empty.")
        if args.edid:
            wanted = set(args.edid)
            targets = [t for t in targets if t["edid"] in wanted]
            if {t["edid"] for t in targets} != wanted:
                raise SystemExit("A requested diagnostic EditorID is not in the audited race/sex batch.")
        if args.form_key:
            wanted_keys = {key.casefold() for key in args.form_key}
            targets = [t for t in targets if t["key"].casefold() in wanted_keys]
            if {t["key"].casefold() for t in targets} != wanted_keys:
                raise SystemExit("A requested FormID key is not in the audited race/sex batch.")
        if args.races and len(targets) > 500:
            raise SystemExit("A merged export must contain at most 500 audited targets.")
        expected = Counter((t["edid"], int(t["formId"], 16), t["sex"]) for t in targets)
        selected = []
        observed = Counter()
        for edid, form_id, expected_sex in expected:
            search = ctypes.create_unicode_buffer(edid)
            if not k.WriteProcessMemory(process, remote + 4096, search, ctypes.sizeof(search), None):
                raise ctypes.WinError(ctypes.get_last_error())
            row = -1
            while True:
                find = LVFINDINFO(flags=2, psz=remote + 4096)
                if not k.WriteProcessMemory(process, remote, ctypes.byref(find), ctypes.sizeof(find), None):
                    raise ctypes.WinError(ctypes.get_last_error())
                row = u.SendMessageW(view, 0x1053, ctypes.c_size_t(row).value, remote)
                if row < 0: break
                values = {label: exchange(0x1073, row, LVITEM(iSubItem=col, pszText=remote + 1024, cchTextMax=2048), view)
                          for label, col in index.items()}
                sex = "female" if values["Female"] == "Yes" else "male"
                if (values["Race"] in races and sex == expected_sex
                        and int(values["Form ID"], 16) & 0xFFFFFF == form_id):
                    selected.append((row, edid))
                    observed[(edid, form_id, sex)] += 1
        if expected != observed:
            raise SystemExit(f"Displayed batch differs from audited targets: missing={expected-observed}, extra={observed-expected}")
        item = LVITEM(stateMask=3, state=0)
        k.WriteProcessMemory(process, remote, ctypes.byref(item), ctypes.sizeof(item), None)
        u.SendMessageW(view, 0x102B, ctypes.c_size_t(-1).value, remote)
        for row, _ in selected:
            item = LVITEM(stateMask=3, state=3 if row == selected[0][0] else 2)
            k.WriteProcessMemory(process, remote, ctypes.byref(item), ctypes.sizeof(item), None)
            u.SendMessageW(view, 0x102B, row, remote)
        actual = u.SendMessageW(view, 0x1032, 0, 0)
        if actual != len(targets): raise SystemExit(f"Expected {len(targets)} selected rows, found {actual}")
        u.SendMessageW(view, 0x1013, selected[0][0], 0)
        if args.focus:
            thread = u.GetWindowThreadProcessId(view, None)
            current_thread = k.GetCurrentThreadId()
            if not u.AttachThreadInput(current_thread, thread, True):
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                u.SetFocus(view)
                if u.GetFocus() != view:
                    raise SystemExit("The native actor list did not accept focus.")
            finally:
                u.AttachThreadInput(current_thread, thread, False)
        row_rect = wintypes.RECT()
        k.WriteProcessMemory(process, remote, ctypes.byref(row_rect), ctypes.sizeof(row_rect), None)
        u.SendMessageW(view, 0x100E, selected[0][0], remote)
        k.ReadProcessMemory(process, remote, ctypes.byref(row_rect), ctypes.sizeof(row_rect), None)
        u.SendMessageW(view, 0x1014, 0, row_rect.top - 20)
        row_rect = wintypes.RECT()
        k.WriteProcessMemory(process, remote, ctypes.byref(row_rect), ctypes.sizeof(row_rect), None)
        u.SendMessageW(view, 0x100E, selected[0][0], remote)
        k.ReadProcessMemory(process, remote, ctypes.byref(row_rect), ctypes.sizeof(row_rect), None)
        point = wintypes.POINT(20, (row_rect.top + row_rect.bottom) // 2)
        u.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
        u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        u.ClientToScreen(view, ctypes.byref(point))
        window_rect = wintypes.RECT()
        u.GetWindowRect(args.window, ctypes.byref(window_rect))
        evidence = {"races": races, "sex": args.sex, "selected": actual, "expected": len(targets),
                    "rows": selected, "selectionMatchesAuditedTargets": True,
                    "firstSelectedPoint": [point.x - window_rect.left, point.y - window_rect.top]}
        evidence["raceCategorySelected"] = races[0] if len(races) == 1 else None
        evidence["sexCategorySelected"] = args.sex if len(races) == 1 else None
        evidence["sortedColumn"] = "Editor ID"
        (state / "current-selection.json").write_text(json.dumps(evidence, indent=2) + "\n")
        print(f"Selected {actual} audited {', '.join(races)} {args.sex or 'both sexes'} actors.")
    finally:
        k.VirtualFreeEx(process, remote, 0, 0x8000)
        k.CloseHandle(process)


if __name__ == "__main__":
    main()
