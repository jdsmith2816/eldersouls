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
                    "--", "dump", str(output), f"staged={staged}", f"upstream={upstream}", f"sde={sde}",
                    f"before={ROOT / 'MO2/mods/Elder Souls - Patches/Elder Souls - General Patch.esp'}", "--",
                    "004A07:Dawnguard.esm", "010DB6:Dawnguard.esm", "012FE6:Dawnguard.esm",
                    "00321D:Dawnguard.esm", "004B13:Dawnguard.esm", "004B32:Dawnguard.esm"],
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


@pytest.mark.parametrize("key", ["004B13", "004B32"])
def test_sde_upper_stage_limit_survives_sda_rebase(staged_records, key):
    records = staged_records[key]
    gate = "GetStage(Quest=005044:Dawnguard.esm) LessThan 200"
    assert gate in records["sde"]
    assert gate in records["staged"]
    assert "GetGlobalValue(Global=5CE511:SeranaDialogAddon.esp) EqualTo 1" in records["staged"]
    assert "GetGlobalValue(Global=00A26E:Dawnguard.esm) EqualTo 0" in records["staged"]
    def other_conditions(text):
        section = text.split("\nCONDITIONS\n", 1)[1].split("\nLINKS", 1)[0]
        return [line for line in section.splitlines() if gate not in line]
    assert other_conditions(records["staged"]) == other_conditions(records["before"])


def test_sde_deleted_courtyard_line_stays_deleted(staged_records):
    records = staged_records["00321D"]
    assert "MajorRecordFlagsRaw => 32\n" in records["sde"]
    assert "MajorRecordFlagsRaw => 32\n" in records.get("staged", records["sde"])
