"""One small offline Match-3 attempt, separate from the campaign unlock file."""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from match3_mission import MISSIONS, Match3Mission

# Bump if the deterministic engine, mission seeds or goals change.
_VERSION = 1
_MAX_BYTES = 384
_FIELDS = {"version", "index", "completed", "swaps"}


def _valid_level(index, completed):
    return (type(index) is int and type(completed) is int and
            0 <= index < len(MISSIONS) and index <= completed <= len(MISSIONS))


def load_attempt(path: Path, completed: int) -> tuple[int, Match3Mission] | None:
    try:
        with path.open("rb") as stream:
            data = stream.read(_MAX_BYTES + 1)
        if len(data) > _MAX_BYTES:
            return None
        item = json.loads(data.decode("utf-8"))
    except (OSError, ValueError):
        return None
    if (not isinstance(item, dict) or set(item) != _FIELDS or
            type(item["version"]) is not int or item["version"] != _VERSION):
        return None
    index, recorded, swaps = item["index"], item["completed"], item["swaps"]
    if not _valid_level(index, recorded) or recorded != completed:
        return None
    mission = MISSIONS[index]
    if not isinstance(swaps, list) or not 1 <= len(swaps) <= mission.moves:
        return None
    game = Match3Mission(mission=mission)
    for swap in swaps:
        if (not isinstance(swap, list) or len(swap) != 2 or
                not game.play(*swap).accepted):
            return None
    return (index, game) if game.outcome == "playing" else None


def save_attempt(path: Path, index: int, completed: int, game: Match3Mission) -> None:
    swaps = game.replay_checkpoint()
    if (not _valid_level(index, completed) or game.mission is not MISSIONS[index] or
            game.outcome != "playing" or not 1 <= len(swaps) <= game.mission.moves):
        raise ValueError("Only the current unfinished Match-3 attempt can be saved")
    record = json.dumps({"version": _VERSION, "index": index,
                         "completed": completed, "swaps": swaps},
                        separators=(",", ":")).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile("wb", dir=path.parent, prefix=".match3-attempt-",
                                delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(record)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def clear_attempt(path: Path) -> None:
    path.unlink(missing_ok=True)
