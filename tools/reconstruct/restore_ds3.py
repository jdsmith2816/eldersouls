"""Restore Classic's DS3 files from the public 1.1.5 archive and original 1.5.3 patches.

Run: python tools/reconstruct/restore_ds3.py
Only MO2/mods/Dark Souls 3 Weapon Pack is changed. Existing replaced
or omitted files are preserved under .scratch/ds3/backup, keyed by their hash.
The unused New Armoury patch and the unreferenced wp_a_1013 textures are omitted:
none can be reproduced from this archive and the original list's patches.
"""
import hashlib
import io
import json
from pathlib import Path, PureWindowsPath
import shutil
import subprocess
import tempfile
import zipfile

from paths import ROOT, SEVENZIP, WABBAJACK, instance_processes
from wjlib import octodiff_apply, wj_hash_bytes, wj_hash_file

ARCHIVE_NAME = "dark_souls_3_weapon_pack_1.1.5.7z"
ARCHIVE_SHA256 = "9fc6828b6d034b01898c31b92d119b68a69c8a01ec7c9f78a94177e13b15158d"
ORIGINAL_HASH = "y+YeKsYH2oE="
MOD = "Dark Souls 3 Weapon Pack"
OMIT = {
    "optional/DS3 Weapon Pack New Armoury Patch.esp",
    "textures/xerperious/ds3/wp_a_1013_a.dds",
    "textures/xerperious/ds3/wp_a_1013_n.dds",
    "textures/xerperious/ds3/wp_a_1013_r.dds",
}
WORK = ROOT / ".scratch" / "ds3"
INSTANCE = ROOT / "MO2"


def require_closed():
    processes = instance_processes(INSTANCE)
    if processes:
        raise SystemExit(f"Close Classic's MO2 and Skyrim before restoring DS3: {processes}")


def backup(path):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    target = WORK / "backup" / digest / path.relative_to(INSTANCE)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        shutil.copy2(path, target)
    if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
        raise RuntimeError(f"Backup verification failed: {target}")
    return target.relative_to(ROOT).as_posix()


def main():
    require_closed()
    archive = ROOT / "MO2" / "downloads" / ARCHIVE_NAME
    if hashlib.sha256(archive.read_bytes()).hexdigest() != ARCHIVE_SHA256:
        raise SystemExit("DS3 1.1.5 archive does not match the verified public mirror.")
    if SEVENZIP is None or not SEVENZIP.is_file():
        raise SystemExit("Configure Wabbajack's 7z through tools/local.toml.")
    if not (INSTANCE / "mods" / MOD).is_dir():
        raise SystemExit("Classic's DS3 mod folder does not exist.")
    WORK.mkdir(parents=True, exist_ok=True)
    rows, omitted = [], []
    with tempfile.TemporaryDirectory(prefix="restore-", dir=WORK) as temporary:
        stage = Path(temporary)
        source = stage / "source"
        subprocess.run([str(SEVENZIP), "x", "-y", f"-o{source}", str(archive)],
                       check=True, capture_output=True)
        data = source / "Dark Souls 3 Weapon Pack LE Rus 1.1.5" / "Data"
        members = {p.relative_to(data).as_posix().lower(): p
                   for p in data.rglob("*") if p.is_file()}
        with zipfile.ZipFile(WABBAJACK) as bundle:
            manifest = json.loads(bundle.read("modlist"))
            directives = [d for d in manifest["Directives"]
                          if d.get("ArchiveHashPath", [None])[0] == ORIGINAL_HASH]
            if len(directives) != 701:
                raise RuntimeError(f"Unexpected DS3 directive count: {len(directives)}")
            for directive in directives:
                dest = PureWindowsPath(directive["To"])
                is_mod = dest.parts[:2] == ("mods", MOD)
                relative = Path(*dest.parts[2:])
                if is_mod and relative.as_posix() in OMIT:
                    omitted.append(relative)
                    continue
                if not is_mod and dest.parts[0] != "TEMP_BSA_FILES":
                    raise RuntimeError(f"Unexpected DS3 destination: {dest}")
                member = PureWindowsPath(directive["ArchiveHashPath"][1]).as_posix().lower()
                basis = members[member].read_bytes() if member in members else b""
                if "PatchID" in directive:
                    buffer = io.BytesIO()
                    octodiff_apply(io.BytesIO(basis), bundle.read(directive["PatchID"]), buffer)
                    output = buffer.getvalue()
                else:
                    output = basis
                actual = wj_hash_bytes(output)
                if actual != directive["Hash"] or len(output) != directive["Size"]:
                    raise RuntimeError(f"Original hash/size mismatch: {dest}")
                staged = stage / "verified" / Path(*dest.parts)
                staged.parent.mkdir(parents=True, exist_ok=True)
                staged.write_bytes(output)
                rows.append({"to": directive["To"], "hash": actual,
                             "size": len(output), "install": is_mod})
        # Verify all recoverable outputs before replacing any installed file.
        require_closed()
        for row in rows:
            if not row["install"]:
                continue
            relative = Path(*PureWindowsPath(row["to"]).parts)
            installed = INSTANCE / relative
            if not installed.resolve().is_relative_to((INSTANCE / "mods" / MOD).resolve()):
                raise RuntimeError(f"DS3 destination escapes its mod folder: {installed}")
            if installed.is_file() and wj_hash_file(installed) == row["hash"]:
                row["action"] = "unchanged"
            else:
                if installed.exists():
                    row["backup"] = backup(installed)
                installed.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(stage / "verified" / relative, installed)
                row["action"] = "restored"
            if installed.stat().st_size != row["size"] or wj_hash_file(installed) != row["hash"]:
                raise RuntimeError(f"Installed hash/size mismatch: {installed}")
        removed = []
        for relative in omitted:
            installed = INSTANCE / "mods" / MOD / relative
            row = {"to": relative.as_posix(), "action": "already absent"}
            if installed.exists():
                row["backup"] = backup(installed)
                installed.unlink()
                row["action"] = "removed"
            removed.append(row)
    report = {"archive": ARCHIVE_NAME, "sha256": ARCHIVE_SHA256,
              "instance": INSTANCE.relative_to(ROOT).as_posix(),
              "verified_outputs": rows, "omitted_unused": removed}
    report_path = WORK / "restoration.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    installed = [r for r in rows if r["install"]]
    meta = INSTANCE / "mods" / MOD / "meta.ini"
    text = meta.read_text(encoding="utf-8")
    old_link = "installationFile=DS3WeaponPack1.1.3.rar"
    if old_link in text:
        backup(meta)
        meta.write_text(text.replace(old_link, f"installationFile={ARCHIVE_NAME}"), encoding="utf-8")
    restored = sum(r["action"] == "restored" for r in installed)
    print(f"Verified {len(rows)} original outputs, including {len(installed)} installed DS3 files; "
          f"restored {restored}, unchanged {len(installed) - restored}; omitted {len(removed)} unused files.")
    print(f"Report: {report_path.relative_to(ROOT)}; backups: .scratch/ds3/backup")


if __name__ == "__main__":
    main()
