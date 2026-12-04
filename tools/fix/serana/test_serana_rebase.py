"""Read back genuine SDA forwards and deliberate edits from the staged General Patch."""
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[3]
WORK = ROOT / ".scratch/groupb/combined/first/steps/serana"


@pytest.fixture(scope="module")
def staged_records(tmp_path_factory):
    staged = WORK / "out/Elder Souls - General Patch.esp"
    upstream = WORK / "state/sda441/SeranaDialogAddon.esp"
    if not staged.is_file() or not upstream.is_file():
        pytest.skip("Requires the staged Group B Serana pass and its pinned SDA source")
    output = tmp_path_factory.mktemp("serana-records")
    sde = ROOT / "MO2/mods/Serana Dialogue Edit/Serana Dialogue Edit.esp"
    subprocess.run(["dotnet", "run", "-c", "Release", "--project", str(Path(__file__).parent / "SeranaRebase"),
                    "--", "dump", str(output), f"staged={staged}", f"upstream={upstream}", f"sde={sde}", "--",
                    "004A07:Dawnguard.esm", "010DB6:Dawnguard.esm", "012FE6:Dawnguard.esm"],
                   check=True, capture_output=True)
    return {directory.name.split("_")[1]: {file.stem: file.read_text(encoding="utf-8")
                                         for file in directory.glob("*.txt")}
            for directory in output.iterdir()}


def test_new_sda_gate_wins_without_removing_sde_script(staged_records):
    records = staged_records["004A07"]
    gate = "GetGlobalValue(Global=5CE511:SeranaDialogAddon.esp) EqualTo 0"
    assert gate not in records["sde"]
    assert gate in records["upstream"]
    assert gate in records["staged"]
    assert "Name => SDECMMRel" in records["sde"]
    assert "Name => SDECMMRel" in records["staged"]
    assert "Object => 029012:Serana Dialogue Edit.esp" in records["staged"]


def test_new_sda_reset_interval_preserves_sde_response(staged_records):
    records = staged_records["010DB6"]
    assert "ResetHours => 0\n" in records["sde"]
    assert "ResetHours => 24\n" in records["upstream"]
    assert "ResetHours => 24\n" in records["staged"]
    assert "ScriptNotes => grim" in records["sde"]
    assert "ScriptNotes => grim" in records["staged"]
    assert "IsInScene() EqualTo 0" in records["staged"]


def test_list_sandbox_integration_is_not_replaced_by_vanilla_gate(staged_records):
    records = staged_records["012FE6"]
    cvr = "GetVMQuestVariable(Quest=04FFE4:Castle Volkihar Rebuilt.esp, VariableName=::CVRCastleSandbox_var) EqualTo 0"
    vanilla = "GetGlobalValue(Global=00587A:Dawnguard.esm) EqualTo 0"
    assert vanilla in records["upstream"]
    assert cvr not in records["upstream"]
    assert cvr in records["staged"]
    assert vanilla not in records["staged"]
    assert "VariableName=::SDECMMRelVar_var) GreaterThanOrEqualTo -49" in records["staged"]
    assert "VariableName=::SDECMMRelVar_var) LessThanOrEqualTo 49" in records["staged"]
