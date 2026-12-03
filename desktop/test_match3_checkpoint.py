"""Bounded resume state for Windows Match-3; synthetic attempts only."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from match3_mission import MISSIONS, Match3Mission
from match3_checkpoint import load_attempt, save_attempt, clear_attempt


class Match3CheckpointTests(unittest.TestCase):
    def test_missing_invalid_and_locked_snapshots_do_not_open(self):
        with TemporaryDirectory() as directory:
            target = Path(directory) / "match3_current_attempt.json"
            self.assertIsNone(load_attempt(target, 0))
            self.assertFalse(target.exists())
            for raw in (b"bad", b" " * 1024,
                        b'{"version":2,"index":0,"completed":0,"swaps":[[0,1]]}',
                        b'{"version":1,"index":2,"completed":0,"swaps":[[0,1]]}',
                        b'{"version":1,"index":0,"completed":0,"swaps":[[5,6]]}',
                        b'{"version":1,"index":0,"completed":0,"swaps":[[true,2]]}'):
                target.write_bytes(raw)
                self.assertIsNone(load_attempt(target, 0))
                self.assertEqual(target.read_bytes(), raw)

    def test_round_trip_replays_future_moves_and_old_progress_is_rejected(self):
        with TemporaryDirectory() as directory:
            target = Path(directory) / "match3_current_attempt.json"
            game = Match3Mission(mission=MISSIONS[0])
            self.assertTrue(game.play(*game.hint()).accepted)
            save_attempt(target, 0, 0, game)
            index, restored = load_attempt(target, 0)
            self.assertEqual(index, 0)
            self.assertEqual((restored.board, restored.goal_progress, restored.moves_left),
                             (game.board, game.goal_progress, game.moves_left))
            second = game.hint()
            self.assertTrue(game.play(*second).accepted)
            self.assertTrue(restored.play(*second).accepted)
            self.assertEqual(restored.board, game.board)
            self.assertEqual(restored.goal_progress, game.goal_progress)
            self.assertIsNone(load_attempt(target, 1))
            raw = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(set(raw), {"version", "index", "completed", "swaps"})
            clear_attempt(target)
            self.assertIsNone(load_attempt(target, 0))

    def test_failed_write_leaves_last_committed_attempt_unchanged(self):
        with TemporaryDirectory() as directory:
            target = Path(directory) / "match3_current_attempt.json"
            game = Match3Mission(mission=MISSIONS[0])
            game.play(*game.hint())
            save_attempt(target, 0, 0, game)
            before = target.read_bytes()
            game.play(*game.hint())
            with patch("match3_checkpoint.os.replace", side_effect=OSError("synthetic failure")):
                with self.assertRaises(OSError):
                    save_attempt(target, 0, 0, game)
            self.assertEqual(target.read_bytes(), before)
            self.assertEqual(list(Path(directory).iterdir()), [target])
            while game.outcome == "playing":
                game.play(*game.hint())
            with self.assertRaises(ValueError):
                save_attempt(target, 0, 0, game)


if __name__ == "__main__":
    unittest.main()
