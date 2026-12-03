"""Local unlock count for the offline Windows Match-3 campaign."""
from pathlib import Path
from tempfile import NamedTemporaryFile
import json
import os

from match3_mission import MISSIONS

_MAX_BYTES = 128


def load_completed(path: Path) -> int:
    try:
        with path.open("rb") as stream:
            raw = stream.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            return 0
        info = json.loads(raw.decode("utf-8"))
        if (not isinstance(info, dict) or set(info) != {"version", "completed"}
                or type(info["version"]) is not int or info["version"] != 1):
            return 0
        count = info["completed"]
        return count if type(count) is int and 0 <= count <= len(MISSIONS) else 0
    except (OSError, ValueError):
        return 0


def advance_completed(current: int, index: int, outcome: str) -> int:
    if outcome == "won" and index == current and 0 <= current < len(MISSIONS):
        return current + 1
    return current


def save_completed(path: Path, count: int) -> int:
    if type(count) is not int or not 0 <= count <= len(MISSIONS):
        raise ValueError("Invalid completed mission count")
    count = max(count, load_completed(path))
    payload = json.dumps({"version": 1, "completed": count}).encode("utf-8")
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
    return count
