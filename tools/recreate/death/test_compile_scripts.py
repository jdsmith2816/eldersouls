"""Reject successful Papyrus compiles that silently selected an unpatched source."""
import subprocess

import pytest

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
