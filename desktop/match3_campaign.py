"""Local unlock progress and fewest winning moves for Windows Match-3."""
from pathlib import Path
from tempfile import NamedTemporaryFile
import json
import os

from match3_mission import MISSIONS

_MAX_BYTES = 256


def load_campaign(path: Path) -> tuple[int, tuple[int | None, ...]]:
    empty = (None,) * len(MISSIONS)
    try:
        with path.open("rb") as stream:
            raw = stream.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            return 0, empty
        info = json.loads(raw.decode("utf-8"))
        if not isinstance(info, dict) or type(info.get("version")) is not int:
            return 0, empty
        count = info.get("completed")
        if type(count) is not int or not 0 <= count <= len(MISSIONS):
            return 0, empty
        if info["version"] == 1 and set(info) == {"version", "completed"}:
            return count, empty
        if info["version"] != 2 or set(info) != {"version", "completed", "best_moves"}:
            return 0, empty
        scores = info["best_moves"]
        if not isinstance(scores, list) or len(scores) != len(MISSIONS):
            return count, empty
        return count, tuple(
            value if i < count and type(value) is int and 1 <= value <= MISSIONS[i].moves
            else None for i, value in enumerate(scores))
    except (OSError, ValueError):
        return 0, empty


def load_completed(path: Path) -> int:
    return load_campaign(path)[0]


def advance_completed(current: int, index: int, outcome: str) -> int:
    if outcome == "won" and index == current and 0 <= current < len(MISSIONS):
        return current + 1
    return current


def _write(path: Path, count: int, scores: tuple[int | None, ...]) -> None:
    payload = json.dumps({"version": 2, "completed": count, "best_moves": scores}).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile("wb", dir=path.parent, prefix=".match3-campaign-",
                                delete=False) as stream:
            temp = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def save_completed(path: Path, count: int) -> int:
    if type(count) is not int or not 0 <= count <= len(MISSIONS):
        raise ValueError("Invalid completed mission count")
    old, scores = load_campaign(path)
    count = max(count, old)
    _write(path, count, scores)
    return count


def save_win(path: Path, current: int, index: int, moves: int) -> tuple[int, tuple[int | None, ...], bool]:
    if (type(current) is not int or not 0 <= current <= len(MISSIONS)
            or type(index) is not int or not 0 <= index < len(MISSIONS)
            or type(moves) is not int or not 1 <= moves <= MISSIONS[index].moves):
        raise ValueError("Invalid mission win")
    stored, old_scores = load_campaign(path)
    current = max(current, stored)
    if index > current:
        raise ValueError("Mission is not yet available")
    completed = advance_completed(current, index, "won")
    scores = list(old_scores)
    better = scores[index] is None or moves < scores[index]
    if better:
        scores[index] = moves
    result = tuple(scores)
    if better or completed != stored:
        _write(path, completed, result)
    return completed, result, better
