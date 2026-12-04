"""Every pytest run is a test run: the tools then refuse to start, close or wait on a real game or call its DevBench
(tools/reconstruct/game_guard.py). Child processes inherit the variable."""
import os

os.environ["ES_TESTING"] = "1"
