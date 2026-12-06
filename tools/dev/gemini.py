"""Ask Gemini through the Antigravity CLI (agy), read-only, with files inlined in the prompt.

Usage:
  python tools/dev/gemini.py "Review these for correctness bugs." --file plugins/x/src/a.cpp --file b.h
  python tools/dev/gemini.py --model gemini-4-hydrogen-low "Summarize this log." --file log.txt

The prompt and files go through stdin as one stream-json message, so size is not limited by the Windows
command line. agy runs in plan mode and its sandbox from a fresh folder under .scratch/gemini, with no
repository access, so it can only answer from what the prompt carries. Each run keeps prompt.md and
result.json there. The agy executable comes from `agy` in tools/local.toml.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import ROOT, local_path  # noqa: E402

DEFAULT_MODEL = "gemini-4-neon-high"


def build_prompt(question: str, files: list[Path]) -> str:
    parts = [question.strip(), "", "Answer only from the text below; do not use tools."]
    for path in files:
        full = path.resolve()
        label = full.relative_to(ROOT).as_posix() if full.is_relative_to(ROOT) else path.name
        text = path.read_text(encoding="utf-8", errors="replace")
        parts += ["", f"=== {label} ===", "```", text.rstrip(), "```"]
    return "\n".join(parts) + "\n"


def parse_result(stdout: str) -> dict:
    """Return the final `result` event of a stream-json run."""
    result = None
    for line in stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("event") == "result":
            result = event["result"]
    if result is None:
        raise RuntimeError("agy produced no result event")
    return result


def require_quota_only() -> None:
    """Refuse to run if agy may fall back to paid credits once the plan quota is spent.

    agy writes useG1Credits to its settings only when it is on; switching it off in /settings removes the key,
    so a missing key means off.
    """
    settings = Path.home() / ".gemini/antigravity-cli/settings.json"
    value = json.loads(settings.read_text(encoding="utf-8")).get("useG1Credits") if settings.is_file() else None
    if value not in (None, False):
        raise SystemExit(f"Turn off Use AI Credits in agy's /settings ({settings}) so calls use only the plan quota.")


def ask(question: str, files: list[Path], model: str, timeout: int) -> tuple[dict, Path]:
    require_quota_only()
    run = ROOT / ".scratch/gemini" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    run.mkdir(parents=True)
    prompt = build_prompt(question, files)
    (run / "prompt.md").write_text(prompt, encoding="utf-8")
    message = json.dumps({"event": "user", "message": {"content": prompt}}) + "\n"
    command = [str(local_path("agy")), "--mode", "plan", "--sandbox", "--model", model,
               "--input-format", "stream-json", "--output-format", "stream-json",
               "--print-timeout", f"{timeout}s"]
    done = subprocess.run(command, input=message, capture_output=True, text=True, encoding="utf-8",
                          cwd=run, timeout=timeout + 60)
    (run / "stderr.txt").write_text(done.stderr, encoding="utf-8")
    result = parse_result(done.stdout)
    (run / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result, run


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("question")
    parser.add_argument("--file", type=Path, action="append", default=[])
    parser.add_argument("--model", default=DEFAULT_MODEL, help="see `agy models`")
    parser.add_argument("--timeout", type=int, default=1200, help="seconds; reviews of whole plugins need 600 to 1200")
    args = parser.parse_args(argv)
    result, run = ask(args.question, args.file, args.model, args.timeout)
    print(result.get("response", ""))
    print(f"[{result.get('status')} in {result.get('duration_seconds', 0):.0f} s; saved in {run}]", file=sys.stderr)
    if result.get("finished_reason") == "print_timeout" or not str(result.get("response", "")).strip():
        print(f"No usable answer: agy stopped at --timeout {args.timeout} s. Rerun with the default 1200 s or longer.", file=sys.stderr)
        return 1
    return 0 if result.get("status") == "SUCCESS" else 1


if __name__ == "__main__":
    sys.exit(main())
