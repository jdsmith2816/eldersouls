"""Keep tests away from a real game.

A test run is marked by ES_TESTING=1, which child processes inherit. The repository's conftest.py sets it for every
pytest run, and importing this module sets it when unittest is already loaded, which no tool outside a test does.
Code that starts, closes or waits on a game instance, or sends a request to a real instance's DevBench port, calls
`refuse_under_tests` first, so a test reaches only its own fakes.
"""
from __future__ import annotations

import os
import sys

TESTING = "ES_TESTING"
DEVBENCH_PORTS = range(8920, 9000)  # lane.py gives instances DevBench ports from 8920; test fakes listen on ephemeral ports.

if "unittest" in sys.modules:
    os.environ.setdefault(TESTING, "1")


def refuse_under_tests(action: str, port: int | None = None) -> None:
    """Raise when a test run would act on a real game: always for process actions, for DevBench only on a real port."""
    if os.environ.get(TESTING) and (port is None or port in DEVBENCH_PORTS):
        raise RuntimeError(f"Refusing {action} under {TESTING}=1: tests must not touch a real game")
