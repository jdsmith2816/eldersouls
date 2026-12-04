"""Time save loads in a running game for `lane.py timings`: each save from the main menu, then each again in game.

Run after `lane.py launch <instance> ... --wait menu`; the game must be at the main menu. The first save loads from
the menu, the rest in game; then every save loads again in game, so each save gets an in-game time.

    python tools/dev/load_probe.py main --save ESUIInputSmoke --save ES228_Base
"""
from __future__ import annotations

import argparse
from datetime import datetime
import sys

import devbench_rows
import lane


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("instance", help="lane name or main")
    parser.add_argument("--save", action="append", required=True, help="save name; repeat for several")
    args = parser.parse_args()
    target = lane.MAIN if args.instance.casefold() == "main" else lane.lane_path(args.instance)
    out = devbench_rows.ROOT / ".scratch" / "load-speed" / "probe" / f"{target.name}-{datetime.now():%Y%m%dT%H%M%S}"
    row = devbench_rows.Row("load-probe", out, port=lane.devbench_port(target), logs=())
    if "Main Menu" not in row.menus():
        sys.exit("load_probe: the game is not at the main menu; launch it with --wait menu first.")
    for save in args.save * 2:
        print(f"{save}: {row.load_save(save, target)} s", flush=True)


if __name__ == "__main__":
    main()
