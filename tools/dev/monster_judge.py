"""Load in eval with `%load tools/dev/monster_judge.py`; call `await judge_frames(...)`."""
from pathlib import Path
import json


async def judge_frames(folder, *, hand_checks=None):
    """Judge only visible facts. Event counters and mechanics stay in the runner's results."""
    folder = Path(folder)
    frames = json.loads((folder / "frames.json").read_text(encoding="utf-8"))
    states = {str(index): dict(creature=frame["name"], check=frame["check"]) for index, frame in enumerate(frames)}
    questions = {
        "creature_visible": {"type": "bool", "instructions": "Is a creature's body visible in the image?"},
        "textured": {"type": "bool", "instructions": "Is the visible creature's body textured, without solid bright purple or checkerboard missing-texture areas?"},
        "bind_pose": {"type": "bool", "instructions": "Is the visible creature in a rigid T-pose or bind pose rather than a natural living or dead pose?"},
        "missing_parts": {"type": "bool", "instructions": "Are body parts visibly cut off or invisible, with abrupt gaps in the creature's body? Do not count a skeleton's normal gaps between bones or body parts occluded by the cage bars."},
        "corpse_grounded": {"type": "bool", "instructions": "Is the creature's corpse lying on the floor, rather than floating above it or sunk through it?"},
        "item_visible": {"type": "bool", "instructions": "Is a dropped loot object visible in the image?"},
        "whole_body": {"type": "bool", "instructions": "Is the creature's whole body inside the image boundaries? Occlusion by cage bars is allowed; a head, foot, wing or tail cut off by an image edge is not."},
    }
    batch = judge_batch(states, questions, images={str(index): [frame["frame"]] for index, frame in enumerate(frames)},
                        intent="Monster sweep frame facts", concurrency=8)
    async for _key, _item in batch.drain_iter():
        pass
    answers, failed, metadata = batch.results(), batch.failed(), batch.status()
    expected_by_check = {
        "alive": {"creature_visible": True, "textured": True, "bind_pose": False, "missing_parts": False, "whole_body": True},
        "combat": {"creature_visible": True, "textured": True, "bind_pose": False, "missing_parts": False, "whole_body": True},
        "corpse": {"creature_visible": True, "textured": True, "bind_pose": False, "missing_parts": False, "corpse_grounded": True, "whole_body": True},
        "dropped-item": {"item_visible": True},
        "negative-hidden": {"creature_visible": False},
        "negative-empty": {"creature_visible": False},
    }
    review, failures, rows = [], [], []
    for index, frame in enumerate(frames):
        key = str(index)
        observed = answers.get(key, {})
        row = dict(**frame, answers=observed, expected=expected_by_check[frame["check"]])
        for question, expected in row["expected"].items():
            probability = observed.get(question, {}).get("bool")
            if probability is None or 0.1 < probability < 0.9:
                review.append(dict(frame=frame["frame"], question=question, probability=probability, error=failed.get(key)))
            elif (probability >= 0.9) != expected:
                failures.append(dict(frame=frame["frame"], question=question, probability=probability, expected=expected))
        rows.append(row)
    agreement = []
    for frame_path, expected in (hand_checks or {}).items():
        row = next(row for row in rows if row["frame"] == frame_path)
        for question, human_value in expected.items():
            probability = row["answers"].get(question, {}).get("bool")
            agrees = probability is not None and (probability >= 0.9 if human_value else probability <= 0.1)
            agreement.append(dict(frame=frame_path, question=question, human=human_value, probability=probability, agrees=agrees))
    visual_verdicts = {}
    for creature in dict.fromkeys(frame["creature"] for frame in frames):
        paths = {frame["frame"] for frame in frames if frame["creature"] == creature}
        visual_verdicts[creature] = "fail" if any(item["frame"] in paths for item in failures) else "review" if any(item["frame"] in paths for item in review) else "pass"
    control = folder.name.startswith("control-")
    checked_paths = set(hand_checks or {})
    required_paths = {frame["frame"] for frame in frames}
    negative_checks = {frame["check"] for frame in frames if frame["frame"] in checked_paths}
    calibrated = (control and bool(frames) and checked_paths == required_paths
                  and {"negative-hidden", "negative-empty"} <= negative_checks
                  and all(item["agrees"] for item in agreement) and not failures and not review)
    result = dict(status="review" if review or control and not calibrated else "fail" if failures else "pass",
                  calibrated=calibrated, model=metadata.get("model"), thresholds=dict(yes=0.9, no=0.1),
                  failures=failures, review=review, hand_check_agreement=agreement, visual_verdicts=visual_verdicts,
                  frames=rows, batch=metadata)
    (folder / "judge.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
