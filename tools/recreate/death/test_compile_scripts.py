"""Reject successful Papyrus compiles that silently selected an unpatched source."""
import json
import subprocess

import pytest

import compile_scripts as compiler_module

from compile_scripts import ROOT, check_entry_calls, compile_source, local_path


def test_shadowed_source_is_rejected_and_patched_source_passes(tmp_path):
    try:
        compiler = local_path("steam_game") / "Papyrus Compiler/PapyrusCompiler.exe"
    except SystemExit:
        pytest.skip("Creation Kit Papyrus compiler is not configured")
    if not compiler.is_file():
        pytest.skip("Creation Kit Papyrus compiler is not configured")
    patched, stock, output = (tmp_path / name for name in ("patched", "stock", "output"))
    for directory in (patched, stock, output):
        directory.mkdir()
    name = "ESCompileMarker.psc"
    plain = "Scriptname ESCompileMarker Hidden\nFunction Test() Global\nEndFunction\n"
    source = patched / name
    source.write_text(plain.replace("EndFunction", "ESDeathEntry.ConfirmStage()\nEndFunction"))
    (stock / name).write_text(plain)
    (patched / "ESDeathEntry.psc").write_text(
        "Scriptname ESDeathEntry Hidden\nFunction ConfirmStage() Global\nEndFunction\n")
    flags = ROOT / "tools/fix/rom/Classic.flg"
    result = subprocess.run([str(compiler), str(source), "-optimize", "-i=" + ";".join(map(str, [stock, patched])),
                             "-o=" + str(output), "-f=" + str(flags)],
                            cwd=output, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    pex = output / "ESCompileMarker.pex"
    with pytest.raises(ValueError, match="ConfirmStage|confirmstage"):
        check_entry_calls(source, pex)
    compile_source(source, output, [stock, patched], compiler, flags)
    source.write_text('Scriptname ESCompileMarker Hidden\n{ ESDeathEntry.NotACall() }\n'
                      'String Function Test() Global\n;/ ESDeathEntry.NotACall() /;\n'
                      '; ESDeathEntry.NotACall()\nReturn "ESDeathEntry.NotACall()"\nEndFunction\n')
    compile_source(source, output, [stock, patched], compiler, flags)


def test_canonical_compile_preserves_skse_declarations(tmp_path, monkeypatch):
    try:
        compiler = local_path("steam_game") / "Papyrus Compiler/PapyrusCompiler.exe"
    except SystemExit:
        pytest.skip("Creation Kit Papyrus compiler is not configured")
    if not compiler.is_file():
        pytest.skip("Creation Kit Papyrus compiler is not configured")
    source_dir = tmp_path / "owned/src"
    source_dir.mkdir(parents=True)
    (source_dir / "ESCompileExtender.psc").write_text(
        'Scriptname ESCompileExtender extends Quest\n'
        'Function Test()\nRegisterForMenu("Main Menu")\nEndFunction\n')
    native = tmp_path / "native/ESDeathNative.psc"
    native.parent.mkdir()
    native.write_bytes((ROOT / "plugins/elder-souls-death/scripts/Source/ESDeathNative.psc").read_bytes())
    flags = tmp_path / "tools/fix/rom/Classic.flg"
    flags.parent.mkdir(parents=True)
    flags.write_bytes((ROOT / "tools/fix/rom/Classic.flg").read_bytes())
    manifest = tmp_path / ".scratch/death-entry/script-overrides.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({
        "scripts": [],
        "declaration_roots": [str(ROOT / ".scratch/stock-1170/Data/Source/Scripts")],
    }))
    (tmp_path / ".scratch/stock-1170/Data/Source/Scripts").mkdir(parents=True)
    run = subprocess.run

    def pinned_inputs(command, **kwargs):
        if command[1] == str(tmp_path / "plugins/elder-souls-death/tools/build_script_overrides.py"):
            return subprocess.CompletedProcess(command, 0)
        return run(command, **kwargs)

    monkeypatch.setattr(compiler_module, "ROOT", tmp_path)
    monkeypatch.setattr(compiler_module, "HERE", source_dir.parent)
    monkeypatch.setattr(subprocess, "run", pinned_inputs)
    output = tmp_path / "stage/compiled"
    compiler_module.compile_scripts(output, native_source=native)
    assert (output / "ESCompileExtender.pex").is_file()
