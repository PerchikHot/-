"""One offline 6×6 Windows Match-3 mission; no profile or UI writes."""
from __future__ import annotations

from dataclasses import dataclass
import random

SIDE = 6
COLORS = 5
BLUE = 0
FALLBACK_BOARD = tuple(
    0 if i in {1, 8} else (1 if i == 2 else (i // SIDE + i % SIDE) % COLORS)
    for i in range(SIDE * SIDE)
)


def _adjacent(a: int, b: int) -> bool:
    return (type(a) is int and type(b) is int and
            0 <= a < SIDE * SIDE and 0 <= b < SIDE * SIDE and
            abs(a // SIDE - b // SIDE) + abs(a % SIDE - b % SIDE) == 1)


def find_matches(board) -> set[int]:
    matched: set[int] = set()
    for row in range(SIDE):
        for col in range(SIDE):
            i = row * SIDE + col
            if col + 2 < SIDE and board[i] == board[i + 1] == board[i + 2]:
                matched.update((i, i + 1, i + 2))
            if row + 2 < SIDE and board[i] == board[i + SIDE] == board[i + SIDE * 2]:
                matched.update((i, i + SIDE, i + SIDE * 2))
    return matched


def _candidates(board):
    for a in range(len(board)):
        for b in (a + 1, a + SIDE):
            if not _adjacent(a, b) or board[a] == board[b]:
                continue
            board[a], board[b] = board[b], board[a]
            stones = tuple(board[i] for i in find_matches(board))
            board[a], board[b] = board[b], board[a]
            if stones:
                yield a, b, stones


@dataclass(frozen=True)
class Move:
    accepted: bool
    waves: int = 0
    shuffled: bool = False


class Match3Mission:
    """Кристальный маяк: collect 12 blue diamonds in nine accepted moves."""

    def __init__(self, *, seed=5824, moves=9, goal=12, board=None):
        if type(moves) is not int or type(goal) is not int or moves < 1 or goal < 1:
            raise ValueError("Mission limits must be positive integers")
        self._rng = random.Random(seed)
        self.moves_left, self.goal = moves, goal
        self.collected = 0
        self.outcome = "playing"
        if board is None:
            self._board = self._fresh_board()
        else:
            self._board = list(board)
            if (len(self._board) != SIDE * SIDE or
                    any(type(tile) is not int or not 0 <= tile < COLORS for tile in self._board) or
                    find_matches(self._board) or not any(_candidates(self._board))):
                raise ValueError("Board must be settled, playable and contain 36 valid tiles")

    @property
    def board(self) -> tuple[int, ...]:
        return tuple(self._board)

    def _fresh_board(self) -> list[int]:
        for _ in range(32):
            trial = [0] * (SIDE * SIDE)
            for i in range(len(trial)):
                blocked = set()
                if i % SIDE >= 2 and trial[i - 1] == trial[i - 2]:
                    blocked.add(trial[i - 1])
                if i >= SIDE * 2 and trial[i - SIDE] == trial[i - SIDE * 2]:
                    blocked.add(trial[i - SIDE])
                trial[i] = self._rng.choice([n for n in range(COLORS) if n not in blocked])
            if any(_candidates(trial)):
                return trial
        return list(FALLBACK_BOARD)

    def hint(self) -> tuple[int, int] | None:
        if self.outcome != "playing":
            return None
        left = max(0, self.goal - self.collected)
        choice = max(_candidates(self._board),
                     key=lambda pair: (min(pair[2].count(BLUE), left), len(pair[2])),
                     default=None)
        return choice[:2] if choice is not None else None

    def play(self, a: int, b: int) -> Move:
        if self.outcome != "playing" or not _adjacent(a, b) or self._board[a] == self._board[b]:
            return Move(False)
        self._board[a], self._board[b] = self._board[b], self._board[a]
        matched = find_matches(self._board)
        if not matched:
            self._board[a], self._board[b] = self._board[b], self._board[a]
            return Move(False)
        self.moves_left -= 1
        waves = 0
        while matched and waves < 24:
            self.collected += sum(self._board[i] == BLUE for i in matched)
            for col in range(SIDE):
                survivors = [self._board[row * SIDE + col] for row in range(SIDE)
                             if row * SIDE + col not in matched]
                fillers = [self._rng.randrange(COLORS) for _ in range(SIDE - len(survivors))]
                for row, tile in enumerate(fillers + survivors):
                    self._board[row * SIDE + col] = tile
            waves += 1
            matched = find_matches(self._board)
        if self.collected >= self.goal:
            self.outcome = "won"
        elif self.moves_left == 0:
            self.outcome = "lost"
        shuffled = bool(matched) or (self.outcome == "playing" and not any(_candidates(self._board)))
        if shuffled:
            self._board = self._fresh_board()
        return Move(True, waves, shuffled)
