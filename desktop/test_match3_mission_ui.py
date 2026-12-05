"""Exercise the real Tk menu and a synthetic game without touching the normal profile."""
import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import nova_desktop


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


def button(root, label):
    for child in descendants(root):
        if isinstance(child, tk.Button) and child.cget("text") == label:
            return child
    raise AssertionError(f"No button: {label}")


@unittest.skipUnless(sys.platform == "win32", "Tk test uses the Windows CI desktop")
class Match3MissionUITest(unittest.TestCase):
    def _win(self, app):
        while app.match3_game.outcome == "playing":
            first, second = app.match3_game.hint()
            app.match3_tiles[first].invoke()
            app.match3_tiles[second].invoke()
        self.assertEqual(app.match3_game.outcome, "won")

    def test_unlocks_replay_and_restart_with_a_temporary_profile(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            nova_desktop, "default_stats_path", return_value=Path(directory) / "stats.json"
        ), patch.object(
            nova_desktop, "favorites_file", return_value=Path(directory) / "favorites.json"
        ):
            app = nova_desktop.NovaDesktop()
            try:
                app.withdraw()
                button(app, "Три в ряд").invoke()
                self.assertEqual(button(app, "2. Двойная орбита").cget("state"), tk.DISABLED)
                self.assertEqual(button(app, "3. Звёздный разлом").cget("state"), tk.DISABLED)
                button(app, "1. Кристальный маяк").invoke()
                self._win(app)
                self.assertTrue((Path(directory) / "match3_campaign.json").exists())
            finally:
                app.destroy()
            restored = nova_desktop.NovaDesktop()
            try:
                restored.withdraw()
                button(restored, "Три в ряд").invoke()
                self.assertEqual(button(restored, "2. Двойная орбита").cget("state"), tk.NORMAL)
                button(restored, "2. Двойная орбита").invoke()
                self.assertEqual(restored.match3_game.moves_left, 12)
                self._win(restored)
                button(restored, "К СПИСКУ МИССИЙ").invoke()
                self.assertEqual(button(restored, "3. Звёздный разлом").cget("state"), tk.NORMAL)
                button(restored, "1. Кристальный маяк").invoke()
                self._win(restored)
                button(restored, "К СПИСКУ МИССИЙ").invoke()
                self.assertEqual(button(restored, "3. Звёздный разлом").cget("state"), tk.NORMAL)
                button(restored, "3. Звёздный разлом").invoke()
                self.assertEqual(restored.match3_game.moves_left, 14)
                self._win(restored)
            finally:
                restored.destroy()
            self.assertEqual(list(Path(directory).iterdir()), [Path(directory) / "match3_campaign.json"])

    def test_winning_result_and_next_mission_use_real_buttons(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            nova_desktop, "default_stats_path", return_value=Path(directory) / "stats.json"
        ), patch.object(
            nova_desktop, "favorites_file", return_value=Path(directory) / "favorites.json"
        ):
            app = nova_desktop.NovaDesktop()
            try:
                app.withdraw()
                button(app, "Три в ряд").invoke()
                button(app, "1. Кристальный маяк").invoke()
                self._win(app)
                used = 9 - app.match3_game.moves_left
                self.assertIn(f"за {used} ходов", app.match3_status.cget("text"))
                self.assertIn("Новый рекорд", app.match3_status.cget("text"))
                button(app, "СЛЕДУЮЩАЯ МИССИЯ").invoke()
                self.assertEqual(app.match3_index, 1)
                self.assertEqual(app.match3_game.moves_left, 12)
            finally:
                app.destroy()

            app = nova_desktop.NovaDesktop()
            try:
                app.withdraw()
                button(app, "Три в ряд").invoke()
                self.assertTrue(any(isinstance(widget, tk.Label) and
                    f"Рекорд: {used}" in widget.cget("text") for widget in descendants(app)))
                button(app, "1. Кристальный маяк").invoke()
                self._win(app)
                self.assertNotIn("Новый рекорд", app.match3_status.cget("text"))
            finally:
                app.destroy()

    def _single_move(self, app):
        first, second = app.match3_game.hint()
        app.match3_tiles[first].invoke()
        app.match3_tiles[second].invoke()

    def test_cold_and_campaign_resume_preserve_the_exact_attempt(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            nova_desktop, "default_stats_path", return_value=Path(directory) / "stats.json"
        ), patch.object(
            nova_desktop, "favorites_file", return_value=Path(directory) / "favorites.json"
        ):
            app = nova_desktop.NovaDesktop()
            try:
                app.withdraw()
                button(app, "Три в ряд").invoke()
                button(app, "1. Кристальный маяк").invoke()
                self._single_move(app)
                before = (app.match3_game.board, app.match3_game.goal_progress, app.match3_game.moves_left)
                self.assertEqual(before[2], 8)
            finally:
                app.destroy()
            restored = nova_desktop.NovaDesktop()
            try:
                restored.withdraw()
                button(restored, "Три в ряд").invoke()
                self.assertIsNone(restored.match3_game)
                with patch.object(nova_desktop.messagebox, "askyesno", return_value=False) as confirmation:
                    button(restored, "Начать заново").invoke()
                confirmation.assert_called_once()
                self.assertIsNone(restored.match3_game)
                button(restored, "Продолжить").invoke()
                self.assertEqual(
                    (restored.match3_game.board, restored.match3_game.goal_progress, restored.match3_game.moves_left),
                    before,
                )
                with patch.object(nova_desktop.messagebox, "askyesno") as confirmation:
                    button(restored, "К СПИСКУ МИССИЙ").invoke()
                confirmation.assert_not_called()
                self.assertIsNone(restored.match3_game)
                self.assertIn(f"Ходов осталось: {before[2]}",
                    next(widget.cget("text") for widget in descendants(restored)
                         if isinstance(widget, tk.Label) and "Сохранена попытка" in widget.cget("text")))
                button(restored, "Продолжить").invoke()
                self.assertEqual(
                    (restored.match3_game.board, restored.match3_game.goal_progress, restored.match3_game.moves_left),
                    before,
                )
            finally:
                restored.destroy()
            self.assertEqual(list(Path(directory).iterdir()), [Path(directory) / "match3_current_attempt.json"])

    def test_leaving_retries_failed_save_and_keeps_live_board_until_success(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            nova_desktop, "default_stats_path", return_value=Path(directory) / "stats.json"
        ), patch.object(
            nova_desktop, "favorites_file", return_value=Path(directory) / "favorites.json"
        ):
            app = nova_desktop.NovaDesktop()
            target = Path(directory) / "match3_current_attempt.json"
            try:
                app.withdraw()
                button(app, "Три в ряд").invoke()
                button(app, "1. Кристальный маяк").invoke()
                with patch.object(nova_desktop, "save_attempt", side_effect=OSError("read-only profile")):
                    self._single_move(app)
                    game = app.match3_game
                    before = (game.board, game.goal_progress, game.moves_left)
                    button(app, "К СПИСКУ МИССИЙ").invoke()
                self.assertFalse(target.exists())
                self.assertIs(app.match3_game, game)
                self.assertIn("Остались в миссии", app.match3_status.cget("text"))
                button(app, "К СПИСКУ МИССИЙ").invoke()
                self.assertTrue(target.is_file())
                self.assertIsNone(app.match3_game)
                button(app, "Продолжить").invoke()
                self.assertEqual(
                    (app.match3_game.board, app.match3_game.goal_progress, app.match3_game.moves_left),
                    before,
                )
            finally:
                app.destroy()

    def test_confirmed_restart_removes_checkpoint_and_error_does_not_stop_play(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            nova_desktop, "default_stats_path", return_value=Path(directory) / "stats.json"
        ), patch.object(
            nova_desktop, "favorites_file", return_value=Path(directory) / "favorites.json"
        ):
            app = nova_desktop.NovaDesktop()
            target = Path(directory) / "match3_current_attempt.json"
            try:
                app.withdraw()
                button(app, "Три в ряд").invoke()
                button(app, "1. Кристальный маяк").invoke()
                self._single_move(app)
                self.assertTrue(target.exists())
                with patch.object(nova_desktop.messagebox, "askyesno", return_value=True):
                    button(app, "НАЧАТЬ ЗАНОВО").invoke()
                self.assertEqual(app.match3_game.moves_left, 9)
                self.assertFalse(target.exists())
                with patch.object(nova_desktop, "save_attempt", side_effect=OSError("synthetic failure")):
                    self._single_move(app)
                self.assertEqual(app.match3_game.moves_left, 8)
                self.assertIn("Не удалось сохранить попытку", app.match3_status.cget("text"))
                self.assertFalse(target.exists())
            finally:
                app.destroy()

    def test_match3_keyboard_moves_focus_without_spending_a_turn(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            nova_desktop, "default_stats_path", return_value=Path(directory) / "stats.json"
        ), patch.object(
            nova_desktop, "favorites_file", return_value=Path(directory) / "favorites.json"
        ):
            app = nova_desktop.NovaDesktop()
            try:
                app.withdraw()
                button(app, "Три в ряд").invoke()
                button(app, "1. Кристальный маяк").invoke()
                tiles = app.match3_tiles
                for key in ("<Left>", "<Right>", "<Up>", "<Down>", "<Return>", "<space>"):
                    self.assertTrue(tiles[0].bind(key))
                with patch.object(tiles[0], "focus_set") as focus:
                    self.assertEqual(app._match3_navigate(0, "Left"), "break")
                    focus.assert_called_once()
                with patch.object(tiles[6], "focus_set") as focus:
                    self.assertEqual(app._match3_navigate(0, "Down"), "break")
                    focus.assert_called_once()
                left = app.match3_game.moves_left
                first, second = app.match3_game.hint()
                self.assertEqual(app._match3_keyboard_select(first), "break")
                self.assertEqual(app.match3_game.moves_left, left)
                self.assertEqual(app._match3_keyboard_select(second), "break")
                self.assertEqual(app.match3_game.moves_left, left - 1)
                self.assertIsNone(app.match3_selected)
            finally:
                app.destroy()

    def test_drag_spends_one_move_and_outside_release_leaves_the_attempt_alone(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            nova_desktop, "default_stats_path", return_value=Path(directory) / "stats.json"
        ), patch.object(
            nova_desktop, "favorites_file", return_value=Path(directory) / "favorites.json"
        ):
            app = nova_desktop.NovaDesktop()
            try:
                app.withdraw()
                button(app, "Три в ряд").invoke()
                button(app, "1. Кристальный маяк").invoke()
                tiles = app.match3_tiles
                first, second = app.match3_game.hint()
                self.assertTrue(tiles[first].bind("<ButtonPress-1>"))
                self.assertTrue(tiles[first].bind("<ButtonRelease-1>"))

                def gesture(start, target):
                    event = SimpleNamespace(widget=tiles[start], x_root=100, y_root=200)
                    self.assertEqual(app._match3_pointer_press(event, start), "break")
                    with patch.object(app, "winfo_containing", return_value=target) as hit:
                        self.assertEqual(app._match3_pointer_release(event), "break")
                        hit.assert_called_once_with(100, 200)

                before = app.match3_game.moves_left
                gesture(first, None)
                gesture(0, tiles[-1])
                self.assertEqual(app.match3_game.moves_left, before)
                self.assertIsNone(app.match3_selected)
                self.assertFalse((Path(directory) / "match3_current_attempt.json").exists())

                # Ordinary clicks still select/deselect a tile, without a move.
                gesture(first, tiles[first])
                self.assertEqual(app.match3_selected, first)
                gesture(first, tiles[first])
                self.assertIsNone(app.match3_selected)
                self.assertEqual(app.match3_game.moves_left, before)

                gesture(first, tiles[second])
                self.assertEqual(app.match3_game.moves_left, before - 1)
                self.assertEqual(len(app.match3_game.replay_checkpoint()), 1)
                self.assertTrue((Path(directory) / "match3_current_attempt.json").is_file())
                self.assertIsNone(app.match3_selected)
                self.assertIsNone(app.match3_pointer_origin)
            finally:
                app.destroy()

    def test_menu_starts_mission_and_other_modes_keep_their_controls(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            nova_desktop, "default_stats_path", return_value=Path(directory) / "stats.json"
        ), patch.object(
            nova_desktop, "favorites_file", return_value=Path(directory) / "favorites.json"
        ):
            app = nova_desktop.NovaDesktop()
            try:
                app.withdraw()
                self.assertEqual(app.current_page, "memory")
                button(app, "Три в ряд").invoke()
                self.assertEqual(app.current_page, "match3")
                button(app, "1. Кристальный маяк").invoke()
                self.assertEqual(len(app.match3_tiles), 36)
                self.assertEqual(app.match3_game.moves_left, 9)
                button(app, "ПОДСКАЗКА").invoke()
                for _ in range(9):
                    if app.match3_game.outcome != "playing":
                        break
                    first, second = app.match3_game.hint()
                    app.match3_tiles[first].invoke()
                    app.match3_tiles[second].invoke()
                self.assertEqual(app.match3_game.outcome, "won")
                self.assertIn("Миссия пройдена", app.match3_status.cget("text"))
                self.assertEqual(app.match3_tiles[0].cget("state"), tk.DISABLED)
                button(app, "НАЧАТЬ ЗАНОВО").invoke()
                self.assertEqual(app.match3_game.moves_left, 9)
                button(app, "Моя галерея").invoke()
                self.assertEqual(app.current_page, "gallery")
                button(app, "Игра на память").invoke()
                self.assertEqual(app.current_page, "memory")
                self.assertTrue(app.buttons)
            finally:
                app.destroy()


if __name__ == "__main__":
    unittest.main()
