"""Tests for the Windows Match-3 campaign, not a saved running attempt."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from match3_mission import MISSIONS, Match3Mission
from match3_campaign import advance_completed, load_campaign, load_completed, save_completed, save_win


class Match3CampaignTests(unittest.TestCase):
    def test_three_missions_have_android_goals_and_each_is_winnable(self):
        self.assertEqual([(m.moves, m.goals) for m in MISSIONS], [
            (9, ((0, 12),)), (12, ((1, 12), (3, 12))),
            (14, ((0, 14), (2, 14), (4, 14))),
        ])
        for mission in MISSIONS:
            game = Match3Mission(mission=mission)
            while game.outcome == "playing":
                self.assertTrue(game.play(*game.hint()).accepted)
            self.assertEqual(game.outcome, "won", mission.title)
            self.assertTrue(all(done >= target for _, done, target in game.goal_progress))

    def test_only_a_win_in_next_locked_step_advances_and_replay_keeps_progress(self):
        self.assertEqual(advance_completed(0, 1, "won"), 0)
        self.assertEqual(advance_completed(0, 0, "lost"), 0)
        self.assertEqual(advance_completed(0, 0, "won"), 1)
        self.assertEqual(advance_completed(1, 1, "won"), 2)
        self.assertEqual(advance_completed(2, 0, "won"), 2)
        self.assertEqual(advance_completed(2, 2, "won"), 3)
        self.assertEqual(advance_completed(3, 2, "won"), 3)

    def test_legacy_unlocks_and_best_scores_survive_replays(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "match3_campaign.json"
            path.write_bytes(b'{"version":1,"completed":2}')
            self.assertEqual(load_campaign(path), (2, (None, None, None)))
            self.assertEqual(save_win(path, 2, 0, 5), (2, (5, None, None), True))
            previous = path.read_bytes()
            self.assertEqual(save_win(path, 1, 0, 7), (2, (5, None, None), False))
            self.assertEqual(save_win(path, 2, 0, 5), (2, (5, None, None), False))
            self.assertEqual(path.read_bytes(), previous)
            self.assertEqual(save_win(path, 2, 0, 4), (2, (4, None, None), True))
            self.assertEqual(save_win(path, 2, 2, 9), (3, (4, None, 9), True))
            self.assertEqual(load_campaign(path), (3, (4, None, 9)))

    def test_never_records_unavailable_or_invalid_runs(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "match3_campaign.json"
            for index, moves in [(1, 4), (0, True), (0, 0), (0, 10)]:
                with self.assertRaises(ValueError):
                    save_win(path, 0, index, moves)
            self.assertFalse(path.exists())
            path.write_bytes(b'{"version":2,"completed":2,"best_moves":[false,7,1]}')
            self.assertEqual(load_campaign(path), (2, (None, 7, None)))

    def test_save_is_bounded_and_invalid_file_is_not_changed_on_read(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "match3_campaign.json"
            self.assertEqual(load_completed(path), 0)
            self.assertFalse(path.exists())
            for invalid in (b"broken", b'{"version":2,"completed":3}',
                            b'{"version":1,"completed":99}', b'{"version":1,"completed":true}',
                            b'{"version":1,"completed":2,"board":[]}', b" " * 1024):
                path.write_bytes(invalid)
                self.assertEqual(load_completed(path), 0)
                self.assertEqual(path.read_bytes(), invalid)
            save_completed(path, 2)
            self.assertEqual(load_completed(path), 2)
            self.assertEqual(list(Path(directory).iterdir()), [path])
            with self.assertRaises(ValueError):
                save_completed(path, 4)
            self.assertEqual(load_completed(path), 2)


if __name__ == "__main__":
    unittest.main()
