"""Build Classic's OAR 3.2.1 settings without using MO2 overwrite.

Run before applying the Open Animation Replacer - ES Config manifest entry.
The settings retain OAR's generated defaults except the two startup overlays.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SETTINGS = {
    "General": {
        "uAnimationLimit": "32767",
        "uHavokHeapSize": "1073741824",
        "bLoadDefaultBehaviorsInMainMenu": "true",
        "uParsingWorkerCount": "4",
    },
    "Filtering": {
        "bFilterOutDuplicateAnimations": "true",
        "bVerifyDuplicateHashesByComparingFileBytes": "false",
    },
    "UI": {
        "bEnableUI": "true",
        "bShowWelcomeBanner": "false",
        "uToggleUIKey": "24",
        "uToggleUIKeyCtrl": "0",
        "uToggleUIKeyShift": "1",
        "uToggleUIKeyAlt": "0",
        "fUIScale": "1.000000",
        "bEnableAnimationQueueProgressBar": "false",
        "fAnimationQueueLingerTime": "5.000000",
        "bEnableAnimationLog": "false",
        "fAnimationLogWidth": "650.000000",
        "uAnimationLogSize": "10",
        "uAnimationActivateLogMode": "2",
        "uAnimationEchoLogMode": "0",
        "uAnimationLoopLogMode": "0",
        "bAnimationLogOnlyActiveGraph": "true",
        "bAnimationLogWriteToTextLog": "false",
        "bEnableAnimationEventLog": "false",
        "bAnimationLogOrderDescending": "true",
        "fAnimationEventLogWidth": "500.000000",
        "fAnimationEventLogHeight": "600.000000",
        "bAnimationEventLogWriteToTextLog": "false",
        "fAnimationLogsOffsetX": "0.000000",
        "fAnimationLogsOffsetY": "30.000000",
    },
    "Workarounds": {"bLegacyKeepRandomResultsByDefault": "true"},
    "Experimental": {"bDisablePreloading": "false", "bIncreaseAnimationLimit": "false"},
    "Debug": {"bEnableDebugDraws": "false"},
}

if __name__ == "__main__":
    target = ROOT / ".scratch/oar-config/mod/SKSE/Plugins/OpenAnimationReplacer.ini"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "\n\n".join(
            f"[{section}]\n" + "\n".join(f"{key} = {value}" for key, value in values.items())
            for section, values in SETTINGS.items()
        ) + "\n",
        encoding="utf-8-sig",
    )
    print(target.relative_to(ROOT))
