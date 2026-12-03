"""Exercise a real NPC dialogue after the recreation is installed in a dev profile.

Does not launch or close Skyrim/MO2, install files, save, or contact a game without
--run. Use only an expendable Dev - Classic session; this teleports Lydia.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import time
import urllib.request


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="Run against the already-owned DevBench game slot")
    parser.add_argument("--url", default="http://127.0.0.1:8920")
    parser.add_argument("--out", type=Path, default=Path(".scratch/ezmenu-devbench.json"))
    args = parser.parse_args()
    if not args.run:
        parser.exit(message="Launch Dev - Classic through tools/dev/lane.py when the slot is free. Install the built menu first, then rerun this script with --run. No game was contacted.\n")
    transcript = []

    def call(tool: str, **params):
        request = urllib.request.Request(args.url.rstrip("/") + "/api/tool/" + tool,
                                         data=json.dumps(params).encode(),
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.loads(response.read())
        transcript.append({"tool": tool, "args": params, "result": result})
        if result.get("error") or result.get("isError"):
            raise RuntimeError(result)
        return result

    def gfx(op: str, path: str, **params):
        result = call("gfx", op=op, menu="Dialogue Menu", path="_root.DialogueMenu_mc." + path, **params)
        if op == "get":
            if "value" not in result:
                raise RuntimeError("Unexpected gfx response; inspect the transcript: " + repr(result))
            return result["value"]
        return result

    def wait_for(predicate, description: str, seconds: float = 12):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.15)
        raise RuntimeError("Timed out waiting for " + description)

    def tap(scan_code: int):
        call("input", action="tap", device="keyboard", key=scan_code, durationMs=60)
        time.sleep(0.2)

    try:
        # Negotiate before input. Unsupported/older harnesses fail here, not midway.
        capabilities = call("input", action="capabilities")
        transcript.append({"inputContract": capabilities})
        call("console", command="coc QASmoke", capture=True)
        time.sleep(2)
        wait_for(lambda: call("inspect", kind="player").get("playerLoaded")
                 and "Loading Menu" not in call("menu", action="list")["openMenus"], "QASmoke to load", 120)
        # A fresh coc game has not reached the quest that enables Lydia.
        call("papyrus", action="call", script="ObjectReference", function="Enable",
             args=[False], self={"form": "0x000A2C94"})
        call("console", command="prid 000A2C94", capture=True)
        call("console", command="moveto player", capture=True)
        time.sleep(1)
        call("papyrus", action="call", script="ObjectReference", function="Activate",
             args=[{"form": "0x14"}, False], self={"form": "0x000A2C94"})
        time.sleep(2)
        # This symbol and the CFG status distinguish our artifact from vanilla/EZ2C.
        assert gfx("get", "cfgStatus") == "loaded", "CFG did not load through GFx's virtual filesystem"
        wait_for(lambda: gfx("get", "menuState") == "list", "Lydia's topic list")
        entries = gfx("get", "entries", depth=3, limit=1000)
        assert isinstance(entries, list) and entries, "NPC supplied no topics"
        call("capture", kind="auto", allowNative=True)
        tap(207)  # DirectInput End, not Flash VK_END.
        assert gfx("get", "selectedIndex") == len(entries)-1
        tap(199)  # Home.
        assert gfx("get", "selectedIndex") == 0
        if len(entries) > 1:
            tap(208)  # Down.
            assert gfx("get", "selectedIndex") == 1
            tap(200)  # Up.
            assert gfx("get", "selectedIndex") == 0
        tap(209)  # Page Down.
        tap(201)  # Page Up.
        selected = gfx("get", "selectedIndex")
        chosen = entries[int(selected)]
        transcript.append({"expectedTopicActivation": chosen})
        call("capture", kind="auto", allowNative=True)
        # Wait for the real NotifyVoiceReady guard. Do not inject callbacks or topic IDs.
        time.sleep(1)
        tap(28)  # Enter activates the highlighted real topic.
        # The game can respond and repopulate immediately. Preserve both state and text.
        gfx("get", "menuState")
        gfx("get", "SubtitleText.text")
        call("capture", kind="auto", allowNative=True)
        time.sleep(1)
        tap(15)  # Tab. During a greeting it skips text; otherwise it exits.
        transcript.append({"result": "Navigation assertions passed. Inspect the capture and spoken reply against expectedTopicActivation before recording activation parity."})
    finally:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(transcript, indent=2), encoding="utf-8")
        print(args.out)


if __name__ == "__main__":
    main()
