"""Regression tests for the first Windows Match-3 mission."""
import unittest
from match3_mission import Match3Mission, find_matches

SYNTHETIC = tuple(
    0 if i in {1, 8} else (1 if i == 2 else (i // 6 + i % 6) % 5)
    for i in range(36)
)


class Match3MissionTests(unittest.TestCase):
    def test_default_mission_is_deterministic_playable_and_winnable(self):
        game = Match3Mission()
        self.assertEqual(game.board, Match3Mission().board)
        self.assertEqual((game.moves_left, game.goal), (9, 12))
        self.assertFalse(find_matches(game.board))
        for _ in range(9):
            if game.outcome != "playing":
                break
            hint = game.hint()
            self.assertIsNotNone(hint)
            self.assertTrue(game.play(*hint).accepted)
            self.assertFalse(find_matches(game.board))
        self.assertEqual(game.outcome, "won")

    def test_invalid_swaps_and_row_wrap_preserve_turn_and_board(self):
        game = Match3Mission(board=SYNTHETIC)
        for action in [(0, 0), (5, 6), (-1, 0), (35, 36), (32, 33)]:
            self.assertFalse(game.play(*action).accepted)
            self.assertEqual(game.board, SYNTHETIC)
            self.assertEqual(game.moves_left, 9)

    def test_last_accepted_move_can_win_and_terminal_board_is_locked(self):
        game = Match3Mission(board=SYNTHETIC, moves=1, goal=3)
        self.assertTrue(game.play(2, 8).accepted)
        self.assertEqual(game.moves_left, 0)
        self.assertEqual(game.outcome, "won")
        self.assertGreaterEqual(game.collected, 3)
        before = game.board
        self.assertFalse(game.play(2, 8).accepted)
        self.assertIsNone(game.hint())
        self.assertEqual(game.board, before)

    def test_last_move_loses_if_goal_unmet(self):
        game = Match3Mission(board=SYNTHETIC, moves=1, goal=999)
        self.assertTrue(game.play(2, 8).accepted)
        self.assertEqual(game.outcome, "lost")

    def test_rejected_fixture_and_readonly_board(self):
        self.assertRaises(ValueError, Match3Mission, board=(0,) * 36)
        self.assertRaises(ValueError, Match3Mission, board=(0,) * 35)
        self.assertIsInstance(Match3Mission().board, tuple)


if __name__ == "__main__":
    unittest.main()
