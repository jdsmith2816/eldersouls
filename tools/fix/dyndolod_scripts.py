"""Restore Zulfardin's shipped vendor script and compile OCW's shipped source.

Run after apply.py, with MO2 closed, before generating LOD. This intentionally
adds a working Tribute vendor that Elder Souls 1.5.3 never had.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import DOWNLOADS, MO2, ROOT, instance_processes, local_path
from wjlib import BsaReader

from dyndolod_messages import pex_objects
from rom.script_edits import normalized_header


def main():
    if instance_processes(MO2):
        raise SystemExit("Close this lane through tools/dev/lane.py before applying")
    work = ROOT / ".scratch/dyndolod-scripts"
    work.mkdir(parents=True, exist_ok=True)
    archive = DOWNLOADS / "Zulfardin-33889-2-2-1588634558.zip"
    bsa_path = work / "Zulfardin, the Wretched Hive.bsa"
    with zipfile.ZipFile(archive) as source:
        with source.open(bsa_path.name) as member, bsa_path.open("wb") as target:
            shutil.copyfileobj(member, target)
    reader = BsaReader(bsa_path)
    try:
        vendor = reader.read("scripts\\aaahousevendorscript.pex")
    finally:
        reader.close()
    pex_objects(vendor)

    ocw = MO2 / "mods/Obscure's College of Winterhold"
    source_name = "cwhcm_setchangeonquestprog_03.psc"
    reader = BsaReader(ocw / "OCW_Obscure's_CollegeofWinterhold.bsa")
    try:
        source_bytes = reader.read("scripts\\source\\" + source_name)
    finally:
        reader.close()
    source = work / source_name
    source.write_bytes(source_bytes)
    output = work / "compiled"
    output.mkdir(exist_ok=True)
    compiler = local_path("steam_game") / "Papyrus Compiler/PapyrusCompiler.exe"
    flags = ROOT / "tools/fix/rom/Classic.flg"
    imports = ROOT / ".scratch/stock-1170/Data/Source/Scripts"
    compiled = output / source.with_suffix(".pex").name
    digest = hashlib.sha256(source_bytes + compiler.read_bytes() + flags.read_bytes())
    for declaration in sorted(imports.glob("*.psc"), key=lambda path: path.name.casefold()):
        digest.update(declaration.name.casefold().encode() + b"\0" + declaration.read_bytes())
    cache = work / "cache" / (digest.hexdigest() + ".pex")
    cache.parent.mkdir(exist_ok=True)
    if cache.exists():
        shutil.copyfile(cache, compiled)
    else:
        compiled.unlink(missing_ok=True)
        command = [str(compiler), str(source), "-optimize", f"-i={imports}", f"-o={output}", f"-f={flags}"]
        result = subprocess.run(command, cwd=work, capture_output=True, text=True)
        (work / "compile.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        if result.returncode or not compiled.is_file():
            raise RuntimeError(f"Papyrus compilation failed; see {work / 'compile.log'}")
        compiled.write_bytes(normalized_header(compiled.read_bytes()))
        pex_objects(compiled.read_bytes())
        shutil.copyfile(compiled, cache)
    pex_objects(compiled.read_bytes())

    repairs = [
        (MO2 / "mods/Zulfardin/scripts/aaahousevendorscript.pex", vendor,
         "Zulfardin 2.2, Nexus 33889, original BSA member. Adds the working Tribute vendor absent in 1.5.3."),
        (ocw / "scripts" / compiled.name, compiled.read_bytes(),
         "OCW 1.6.1, Nexus 20514, shipped scripts/source/" + source_name + "; compiled without source edits."),
    ]
    rows = []
    for target, data, provenance in repairs:
        if target.exists() and target.read_bytes() != data:
            raise ValueError(f"Refusing to replace an unrelated loose script: {target}")
    for target, data, provenance in repairs:
        changed = not target.exists()
        target.parent.mkdir(parents=True, exist_ok=True)
        if changed:
            target.write_bytes(data)
        if target.read_bytes() != data:
            raise ValueError(f"Installed script differs: {target}")
        rows.append({"path": str(target.relative_to(MO2)), "sha256": hashlib.sha256(data).hexdigest(),
                     "source": provenance, "changed": changed, "objects": pex_objects(data)})
    (work / "report.json").write_text(json.dumps({"lane": str(MO2), "compiler": str(compiler),
        "sourceSha256": hashlib.sha256(source_bytes).hexdigest(), "repairs": rows}, indent=2), encoding="utf-8")
    print(f"Verified {len(rows)} scripts; installed {sum(row['changed'] for row in rows)}. Evidence: {work / 'report.json'}")


if __name__ == "__main__":
    main()
