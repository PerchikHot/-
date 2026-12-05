"""Headless tests for the Nova Windows preview state machine."""
import unittest
import random
import tempfile
from collections import Counter
from pathlib import Path

from nova_desktop import memory_completion_percent, SYMBOLS, next_slideshow_delay_ms, MemoryGame, random_candidate_indices, unseen_candidate_indices, memory_key_to_index, memory_grid_next_index, is_new_game_key, is_oversized_image, is_safe_gallery_preview, gallery_matches_query, collect_gallery_images, natural_gallery_key




class MemoryKeyboardNavigationTests(unittest.TestCase):
    def test_arrow_keys_move_focus_without_flipping_or_row_wrap(self):
        # 4x4 board; movement clamps at edges and never crosses a row
        # horizontally. All other keys leave the selection untouched.
        self.assertEqual(memory_grid_next_index(0, "Right", 16, 4), 1)
        self.assertEqual(memory_grid_next_index(3, "Right", 16, 4), 3)
        self.assertEqual(memory_grid_next_index(4, "Left", 16, 4), 4)
        self.assertEqual(memory_grid_next_index(5, "Up", 16, 4), 1)
        self.assertEqual(memory_grid_next_index(5, "Down", 16, 4), 9)
        self.assertEqual(memory_grid_next_index(15, "Down", 16, 4), 15)
        self.assertEqual(memory_grid_next_index(7, "Enter", 16, 4), 7)
        # Two-column easy mode uses the same rules.
        self.assertEqual(memory_grid_next_index(1, "Down", 4, 2), 3)
        self.assertEqual(memory_grid_next_index(2, "Left", 4, 2), 2)

    def test_invalid_grid_state_is_not_used_as_button_index(self):
        for index, count, columns in [(-1, 16, 4), (16, 16, 4),
                                      (0, 0, 4), (0, 4, 0), (True, 4, 2)]:
            with self.assertRaises(ValueError):
                memory_grid_next_index(index, "Right", count, columns)


class MemoryProgressTests(unittest.TestCase):
    def test_live_progress_is_bounded_for_all_difficulties(self):
        for pairs in (2, 4, 6, 8):
            self.assertEqual(memory_completion_percent(0, pairs), 0)
            self.assertEqual(memory_completion_percent(2, pairs), 100 // pairs)
            self.assertEqual(memory_completion_percent(pairs * 2, pairs), 100)
            self.assertEqual(memory_completion_percent(999, pairs), 100)
        for count, pairs in [(-1, 4), (1, 0), (1, True), (1.5, 4)]:
            with self.assertRaises(ValueError):
                memory_completion_percent(count, pairs)


class MemoryReplayTests(unittest.TestCase):
    def test_replay_preserves_board_but_marks_practice_unranked(self):
        from nova_desktop import NovaDesktop

        class FakeWindow:
            _pending_hide = None
            _pending_hint = None
            daily_mode = False
            perfect_mode = False
            pair_count = 4
            last_memory_seed = 314159
            practice_replay = False

            def _show(self, page):
                self.page = page

        window = FakeWindow()
        NovaDesktop._new_game(window, reuse_seed=True)
        original = window.game.cards.copy()
        self.assertTrue(window.practice_replay)
        self.assertEqual(window.page, "memory")
        window.game.choose(0)
        NovaDesktop._new_game(window, reuse_seed=True)
        self.assertEqual(window.game.cards, original)
        self.assertEqual(window.game.moves, 0)
        self.assertTrue(window.practice_replay)
        NovaDesktop._new_game(window)
        self.assertFalse(window.practice_replay)


class MemoryDifficultyTests(unittest.TestCase):
    def test_every_difficulty_can_be_completed_and_invalid_sizes_are_rejected(self):
        for pairs in (2, 4, 6, 8):
            game = MemoryGame(seed=3, pair_count=pairs)
            self.assertEqual(len(game.cards), pairs * 2)
            for symbol in SYMBOLS[:pairs]:
                a, b = [i for i, card in enumerate(game.cards) if card == symbol]
                game.choose(a)
                outcome = game.choose(b)
            self.assertEqual(outcome, "win")
            self.assertEqual(game.moves, pairs)
            self.assertEqual(game.score, sum(100 + 25 * i for i in range(pairs)))
        for pairs in (0, 3, 9):
            with self.assertRaises(ValueError):
                MemoryGame(pair_count=pairs)


class MemoryStarRatingTests(unittest.TestCase):
    def test_stars_require_completion_and_reward_efficient_solving(self):
        game = MemoryGame(seed=42, pair_count=4)
        self.assertEqual(game.completion_stars(), 0)
        game.matched.update(range(len(game.cards)))
        for moves, expected in ((4, 3), (5, 2), (8, 2), (9, 1)):
            game.moves = moves
            self.assertEqual(game.completion_stars(), expected)
        game.failed = True
        self.assertEqual(game.completion_stars(), 0)

    def test_hint_assisted_win_shows_practice_rating_not_perfect_stars(self):
        game = MemoryGame(seed=5, pair_count=2)
        self.assertIsNotNone(game.peek_pair())
        game.hide_hint()
        for symbol in SYMBOLS[:2]:
            a, b = [i for i, card in enumerate(game.cards) if card == symbol]
            game.choose(a)
            outcome = game.choose(b)
        self.assertEqual(outcome, "win")
        self.assertEqual(game.moves, 2)
        self.assertEqual(game.completion_stars(), 1)

class MemoryTimeTrialTests(unittest.TestCase):
    def test_countdown_expires_without_awarding_a_win(self):
        now = [100.0]
        game = MemoryGame(seed=5, pair_count=2, time_limit_seconds=90,
                          clock=lambda: now[0])
        self.assertEqual(game.remaining_seconds(), 90)
        self.assertIsNone(game.peek_pair())
        self.assertEqual(game.choose(0), "first")
        now[0] = 189.2
        self.assertEqual(game.remaining_seconds(), 1)
        now[0] = 190.0
        self.assertEqual(game.choose(1), "lost")
        self.assertTrue(game.failed)
        self.assertEqual(game.remaining_seconds(), 0)
        self.assertEqual(game.moves, 0)
        self.assertEqual(game.choose(2), "ignored")

    def test_minimize_pauses_trial_without_granting_extra_time(self):
        now = [100.0]
        game = MemoryGame(seed=7, pair_count=2, time_limit_seconds=30,
                          clock=lambda: now[0])
        now[0] = 110.0
        game.pause_timer()
        self.assertEqual(game.remaining_seconds(), 20)
        now[0] = 300.0
        self.assertEqual(game.remaining_seconds(), 20)
        self.assertFalse(game.expire_if_needed())
        self.assertEqual(game.choose(0), "ignored")
        game.resume_timer()
        game.resume_timer()  # Duplicate Windows Map event is idempotent.
        self.assertEqual(game.remaining_seconds(), 20)
        now[0] = 319.0
        self.assertEqual(game.remaining_seconds(), 1)
        now[0] = 320.0
        self.assertTrue(game.expire_if_needed())
        self.assertTrue(game.failed)

    def test_minimize_after_deadline_cannot_rescue_failed_trial(self):
        now = [0.0]
        game = MemoryGame(seed=7, pair_count=2, time_limit_seconds=10,
                          clock=lambda: now[0])
        now[0] = 11.0
        game.pause_timer()
        self.assertTrue(game.failed)
        game.resume_timer()
        self.assertEqual(game.remaining_seconds(), 0)

    def test_completed_board_stays_won_when_clock_advances(self):
        now = [0.0]
        game = MemoryGame(seed=1, pair_count=2, time_limit_seconds=10,
                          clock=lambda: now[0])
        for symbol in SYMBOLS[:2]:
            a, b = [i for i, card in enumerate(game.cards) if card == symbol]
            game.choose(a)
            result = game.choose(b)
        self.assertEqual(result, "win")
        now[0] = 100.0
        self.assertFalse(game.expire_if_needed())
        self.assertFalse(game.failed)

    def test_invalid_time_limits_are_rejected(self):
        for seconds in (0, 9, 601, True, 10.5, "90"):
            with self.assertRaises(ValueError):
                MemoryGame(time_limit_seconds=seconds)


class MemoryMoveLimitTests(unittest.TestCase):
    def test_move_limit_loses_after_last_allowed_mismatch(self):
        game = MemoryGame(seed=12, pair_count=2, move_limit=2)
        a = 0
        b = next(i for i in range(1, 4) if game.cards[i] != game.cards[a])
        self.assertEqual(game.choose(a), "first")
        self.assertEqual(game.choose(b), "miss")
        game.hide_mismatch()
        self.assertEqual(game.choose(a), "first")
        self.assertEqual(game.choose(b), "lost")
        self.assertTrue(game.failed)
        self.assertEqual(game.moves, 2)
        self.assertEqual(game.choose(a), "ignored")
        self.assertIsNone(game.peek_pair())

    def test_perfect_solution_wins_and_move_limit_disallows_hints(self):
        game = MemoryGame(seed=8, pair_count=4, move_limit=4)
        self.assertIsNone(game.peek_pair())
        for symbol in SYMBOLS[:4]:
            a, b = [i for i, card in enumerate(game.cards) if card == symbol]
            game.choose(a)
            result = game.choose(b)
        self.assertEqual(result, "win")
        self.assertFalse(game.failed)
        self.assertEqual(game.moves, 4)

    def test_invalid_limits_are_rejected(self):
        for limit in (0, 1, 2, True, 3.5):
            with self.assertRaises(ValueError):
                MemoryGame(pair_count=4, move_limit=limit)


class MemoryHintTests(unittest.TestCase):
    def test_hints_reveal_a_real_pair_without_marking_it_matched(self):
        game = MemoryGame(seed=12)
        first = game.peek_pair()
        self.assertIsNotNone(first)
        a, b = first
        self.assertNotEqual(a, b)
        self.assertEqual(game.cards[a], game.cards[b])
        self.assertEqual(game.hints_used, 1)
        self.assertEqual(game.moves, 0)
        self.assertEqual(game.matched, set())
        self.assertEqual(game.choose(a), "ignored")
        self.assertIsNone(game.peek_pair())
        game.hide_hint()
        self.assertEqual(game.choose(a), "first")
        game.flipped.clear()
        second = game.peek_pair()
        self.assertIsNotNone(second)
        game.hide_hint()
        self.assertIsNone(game.peek_pair())
        self.assertEqual(game.hints_used, 2)

    def test_paused_game_cannot_reveal_hint_or_consume_quota(self):
        game = MemoryGame(seed=9)
        game._paused_at = 100.0
        self.assertIsNone(game.peek_pair())
        self.assertEqual(game.hints_used, 0)
        game._paused_at = None
        self.assertIsNotNone(game.peek_pair())

    def test_hint_cannot_bypass_pending_mismatch_or_completed_game(self):
        game = MemoryGame(seed=9)
        self.assertEqual(game.choose(0), "first")
        self.assertIsNone(game.peek_pair())
        game.flipped.clear()
        game.matched = set(range(16))
        self.assertIsNone(game.peek_pair())
        self.assertEqual(game.hints_used, 0)


class MemoryStreakTests(unittest.TestCase):
    def test_combo_points_reward_consecutive_matches_and_reset_on_miss(self):
        game = MemoryGame(seed=4)
        for expected in (100, 225):
            available = [i for i in range(16) if i not in game.matched]
            a = available[0]
            b = next(i for i in available if i != a and game.cards[i] == game.cards[a])
            self.assertEqual(game.choose(a), "first")
            self.assertEqual(game.choose(b), "match")
            self.assertEqual(game.score, expected)
        available = [i for i in range(16) if i not in game.matched]
        a = available[0]
        b = next(i for i in available if game.cards[i] != game.cards[a])
        game.choose(a)
        self.assertEqual(game.choose(b), "miss")
        game.hide_mismatch()
        self.assertEqual(game.score, 225)
        available = [i for i in range(16) if i not in game.matched]
        a = available[0]
        b = next(i for i in available if i != a and game.cards[i] == game.cards[a])
        game.choose(a)
        game.choose(b)
        self.assertEqual(game.score, 325)
        self.assertEqual(MemoryGame(seed=4).score, 0)

    def test_streak_increases_on_matches_and_resets_after_mistake(self):
        game = MemoryGame(seed=12)
        first_symbol = game.cards[0]
        partner = next(i for i in range(1, 16) if game.cards[i] == first_symbol)
        self.assertEqual(game.choose(0), "first")
        self.assertEqual(game.choose(partner), "match")
        self.assertEqual((game.match_streak, game.best_streak), (1, 1))
        remaining = [i for i in range(16) if i not in game.matched]
        a = remaining[0]
        b = next(i for i in remaining[1:] if game.cards[i] != game.cards[a])
        self.assertEqual(game.choose(a), "first")
        self.assertEqual(game.choose(b), "miss")
        self.assertEqual((game.match_streak, game.best_streak), (0, 1))
        game.hide_mismatch()
        remaining = [i for i in range(16) if i not in game.matched]
        a = remaining[0]
        b = next(i for i in remaining[1:] if game.cards[i] == game.cards[a])
        self.assertEqual(game.choose(a), "first")
        self.assertEqual(game.choose(b), "match")
        self.assertEqual((game.match_streak, game.best_streak), (1, 1))

    def test_perfect_run_keeps_full_streak(self):
        game = MemoryGame(seed=3, perfect_mode=True)
        for symbol in SYMBOLS:
            pair = [i for i, card in enumerate(game.cards) if card == symbol]
            game.choose(pair[0])
            game.choose(pair[1])
        self.assertEqual((game.match_streak, game.best_streak), (8, 8))


class PerfectChallengeTests(unittest.TestCase):
    def test_first_mismatch_ends_game_and_blocks_future_moves(self):
        game = MemoryGame(seed=12, perfect_mode=True)
        right = next(i for i in range(1, 16) if game.cards[i] != game.cards[0])
        self.assertEqual(game.choose(0), "first")
        self.assertEqual(game.choose(right), "lost")
        self.assertTrue(game.failed)
        self.assertEqual(game.moves, 1)
        self.assertEqual(game.choose(2), "ignored")
        self.assertIsNone(game.peek_pair())
        game.hide_mismatch()
        self.assertEqual(game.choose(0), "ignored")

    def test_perfect_win_requires_all_pairs_without_hints(self):
        game = MemoryGame(seed=7, perfect_mode=True)
        self.assertIsNone(game.peek_pair())
        for symbol in SYMBOLS:
            indices = [i for i, card in enumerate(game.cards) if card == symbol]
            self.assertEqual(game.choose(indices[0]), "first")
            result = game.choose(indices[1])
        self.assertEqual(result, "win")
        self.assertEqual(game.moves, 8)
        self.assertFalse(game.failed)
        self.assertEqual(game.hints_used, 0)
        self.assertEqual(game.choose(0), "ignored")


class GalleryOrFilterTests(unittest.TestCase):
    def test_folder_and_filename_lists_match_either_value(self):
        root = Path("gallery")
        erza = root / "Erza" / "portrait.png"
        rias = root / "Rias" / "scene.jpg"
        other = root / "Misc" / "draft.png"
        self.assertTrue(gallery_matches_query(erza, "folder:erza,rias", root))
        self.assertTrue(gallery_matches_query(rias, "folder:erza,rias", root))
        self.assertFalse(gallery_matches_query(other, "folder:erza,rias", root))
        self.assertTrue(gallery_matches_query(erza, "name:portrait,scene", root))
        self.assertTrue(gallery_matches_query(rias, "name:portrait,scene", root))
        self.assertFalse(gallery_matches_query(other, "name:portrait,scene", root))
        self.assertFalse(gallery_matches_query(erza, "-folder:erza,rias", root))
        self.assertTrue(gallery_matches_query(other, "-folder:erza,rias", root))
        self.assertFalse(gallery_matches_query(rias, "-name:portrait,scene", root))
        self.assertFalse(gallery_matches_query(erza, "folder:erza,", root))
        self.assertFalse(gallery_matches_query(erza, "name:", root))

class GalleryPathListTests(unittest.TestCase):
    def test_multiple_relative_paths_include_or_exclude_without_file_reads(self):
        root = Path("gallery")
        erza = root / "characters" / "erza" / "001.png"
        rias = root / "characters" / "rias" / "002.jpg"
        misc = root / "drafts" / "003.png"
        query = "path:characters/erza,characters/rias"
        self.assertTrue(gallery_matches_query(erza, query, root))
        self.assertTrue(gallery_matches_query(rias, query, root))
        self.assertFalse(gallery_matches_query(misc, query, root))
        self.assertFalse(gallery_matches_query(erza, "-path:characters/erza,drafts", root))
        self.assertTrue(gallery_matches_query(rias, "-path:characters/erza,drafts", root))
        self.assertFalse(gallery_matches_query(erza, "path:characters/erza,", root))
        self.assertFalse(gallery_matches_query(erza, "-path:", root))
        self.assertFalse(gallery_matches_query(erza, query, None))
        # Windows-style separators are normalized only for searching.
        self.assertTrue(gallery_matches_query(erza, r"path:characters\erza,characters\rias", root))


class GallerySlideshowTests(unittest.TestCase):
    def test_slideshow_speed_cycles_predictably(self):
        self.assertEqual(next_slideshow_delay_ms(5000), 10000)
        self.assertEqual(next_slideshow_delay_ms(10000), 3000)
        self.assertEqual(next_slideshow_delay_ms(3000), 5000)
        self.assertEqual(next_slideshow_delay_ms(-1), 5000)

    def test_slideshow_uses_non_repeating_gallery_and_stops_outside_tab(self):
        from nova_desktop import NovaDesktop

        class FakeGallery:
            slideshow_enabled = True
            current_page = "gallery"
            visible_gallery_indices = [0, 1]
            _slideshow_job = None
            shown = 0
            scheduled_delay = None
            window_state = "normal"

            def state(self):
                return self.window_state

            def _random_image(self):
                self.shown += 1

            def _slideshow_tick(self):
                return NovaDesktop._slideshow_tick(self)

            def after(self, delay, _callback):
                self.scheduled_delay = delay
                return "pending-timer"

            def _stop_slideshow(self):
                self.slideshow_enabled = False

        fake = FakeGallery()
        NovaDesktop._slideshow_tick(fake)
        self.assertEqual(fake.shown, 1)
        self.assertEqual(fake.scheduled_delay, 5000)
        self.assertEqual(fake._slideshow_job, "pending-timer")
        fake.current_page = "memory"
        NovaDesktop._slideshow_tick(fake)
        self.assertFalse(fake.slideshow_enabled)
        self.assertEqual(fake.shown, 1)

    def test_minimized_window_does_not_decode_new_images(self):
        from nova_desktop import NovaDesktop

        class MinimizedGallery:
            slideshow_enabled = True
            current_page = "gallery"
            visible_gallery_indices = [0, 1]
            _slideshow_job = None
            shown = 0

            def state(self):
                return "iconic"

            def _random_image(self):
                self.shown += 1

            def _slideshow_tick(self):
                return NovaDesktop._slideshow_tick(self)

            def after(self, delay, callback):
                self.delay = delay
                return "scheduled"

            def _stop_slideshow(self):
                self.slideshow_enabled = False

        fake = MinimizedGallery()
        NovaDesktop._slideshow_tick(fake)
        self.assertEqual(fake.shown, 0)
        self.assertTrue(fake.slideshow_enabled)
        self.assertEqual(fake.delay, 5000)
        self.assertEqual(fake._slideshow_job, "scheduled")


class GalleryNavigationTests(unittest.TestCase):
    def test_wraps_and_handles_empty_gallery(self):
        from nova_desktop import gallery_step_index
        self.assertIsNone(gallery_step_index(None, 0, 1))
        self.assertIsNone(gallery_step_index(0, 3, 0))
        self.assertEqual(gallery_step_index(None, 3, 1), 0)
        self.assertEqual(gallery_step_index(None, 3, -1), 2)
        self.assertEqual(gallery_step_index(2, 3, 1), 0)
        self.assertEqual(gallery_step_index(0, 3, -1), 2)
        self.assertEqual(gallery_step_index(1, 3, 1), 2)
        self.assertEqual(gallery_step_index(99, 3, -1), 2)


class GalleryPageNavigationTests(unittest.TestCase):
    def test_page_keys_jump_ten_images_and_wrap_without_skipping_filters(self):
        from nova_desktop import gallery_step_index, gallery_shortcut_action
        self.assertEqual(gallery_shortcut_action("Prior", 0), "previous_page")
        self.assertEqual(gallery_shortcut_action("Next", 0), "next_page")
        self.assertEqual(gallery_step_index(3, 25, 10), 13)
        self.assertEqual(gallery_step_index(23, 25, 10), 8)
        self.assertEqual(gallery_step_index(3, 25, -10), 18)
        self.assertEqual(gallery_step_index(None, 25, 10), 0)
        self.assertEqual(gallery_step_index(None, 25, -10), 24)
        self.assertIsNone(gallery_step_index(0, 0, 10))
        self.assertIsNone(gallery_step_index(0, 10, 0))


class GalleryPreviewVisibilityTests(unittest.TestCase):
    def test_preview_disappears_when_filter_or_rescan_excludes_file(self):
        from nova_desktop import gallery_preview_is_visible
        first = Path('gallery/first.png')
        second = Path('gallery/second.png')
        self.assertTrue(gallery_preview_is_visible(first, [first, second]))
        self.assertFalse(gallery_preview_is_visible(first, [second]))
        self.assertFalse(gallery_preview_is_visible(first, []))
        self.assertFalse(gallery_preview_is_visible(None, [first]))


class GallerySelectionRefreshTests(unittest.TestCase):
    def test_preserves_selected_image_after_rescan_or_filter(self):
        from nova_desktop import gallery_preview_index
        first = Path('gallery/first.png')
        second = Path('gallery/second.png')
        self.assertEqual(gallery_preview_index(second, [first, second]), 1)
        self.assertEqual(gallery_preview_index(second, [second, first]), 0)
        self.assertIsNone(gallery_preview_index(second, [first]))
        self.assertIsNone(gallery_preview_index(None, [first]))


class GalleryPreviewRaceTests(unittest.TestCase):
    def test_locked_or_deleted_file_is_skipped_without_crashing(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            photo = Path(tmp) / "photo.png"
            photo.write_bytes(b"preview")
            self.assertTrue(is_safe_gallery_preview(photo))
            with patch.object(Path, "stat", side_effect=PermissionError("locked")):
                self.assertFalse(is_safe_gallery_preview(photo))
            photo.unlink()
            self.assertFalse(is_safe_gallery_preview(photo))


class GalleryRootSafetyTests(unittest.TestCase):
    def test_does_not_scan_symlinked_gallery_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "private"
            source.mkdir()
            (source / "image.png").write_bytes(b"sample")
            linked = base / "gallery-link"
            try:
                linked.symlink_to(source, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("Directory symlinks unavailable")
            self.assertEqual(collect_gallery_images(linked), [])
            self.assertEqual(collect_gallery_images(source), [source / "image.png"])


class GalleryJunctionSafetyTests(unittest.TestCase):
    def test_skips_junction_like_folder_without_losing_sibling_images(self):
        from unittest.mock import patch
        from nova_desktop import is_linked_gallery_directory
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            linked = root / "linked"
            linked.mkdir()
            (linked / "hidden.png").write_bytes(b"not scanned")
            visible = root / "visible.png"
            visible.write_bytes(b"safe")
            original = is_linked_gallery_directory

            def is_link(path):
                return path.name == "linked" or original(path)

            with patch("nova_desktop.is_linked_gallery_directory", side_effect=is_link):
                self.assertEqual(collect_gallery_images(root), [visible])


class GalleryScanResilienceTests(unittest.TestCase):
    def test_locked_file_does_not_hide_other_images(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            locked = root / "locked.png"
            good = root / "good.png"
            locked.write_bytes(b"unreadable")
            good.write_bytes(b"visible")
            original = Path.is_file

            def is_file(path):
                if path.name == "locked.png":
                    raise PermissionError("locked by another program")
                return original(path)

            with patch.object(Path, "is_file", new=is_file):
                self.assertEqual(collect_gallery_images(root), [good])

    def test_folder_picker_starts_in_selected_library(self):
        from unittest.mock import patch
        from nova_desktop import NovaDesktop
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            class FakeApp:
                gallery_root = root
                requested = None

                def _request_gallery_scan(self, selected):
                    self.requested = selected

            fake = FakeApp()
            with patch("nova_desktop.filedialog.askdirectory", return_value=str(root / "new")) as picker:
                NovaDesktop._choose_folder(fake)
            self.assertEqual(picker.call_args.kwargs["initialdir"], str(root))
            self.assertEqual(fake.requested, root / "new")
            self.assertEqual(fake.gallery_root, root)


class FolderPickerShortcutTests(unittest.TestCase):
    def test_ctrl_o_opens_gallery_folder_picker_only(self):
        from nova_desktop import gallery_shortcut_action, NovaDesktop
        self.assertEqual(gallery_shortcut_action('o', 0x4), 'choose_folder')
        self.assertEqual(gallery_shortcut_action('O', 0x4), 'choose_folder')
        self.assertIsNone(gallery_shortcut_action('o', 0))

        class FakeGallery:
            current_page = 'gallery'
            opened = False

            def _choose_folder(self):
                self.opened = True

            def attributes(self, _name):
                return False

        fake = FakeGallery()
        self.assertEqual(NovaDesktop._handle_memory_key(fake, type('Event', (), {'keysym': 'o', 'state': 0x4})()), 'break')
        self.assertTrue(fake.opened)


class GalleryCopyPathTests(unittest.TestCase):
    def test_f4_copies_selected_local_path_and_handles_empty_selection(self):
        from nova_desktop import gallery_shortcut_action, NovaDesktop
        self.assertEqual(gallery_shortcut_action("F4", 0), "copy_path")

        class FakeList:
            selection = ()
            def curselection(self):
                return self.selection

        class FakeStatus:
            def config(self, **kwargs):
                self.text = kwargs["text"]

        class FakeGallery:
            current_page = "gallery"
            gallery_list = FakeList()
            gallery_status = FakeStatus()
            gallery_files = [Path("gallery") / "image.png"]
            visible_gallery_indices = [0]
            copied = None
            def clipboard_clear(self):
                self.copied = None
            def clipboard_append(self, value):
                self.copied = value
            def _copy_gallery_path(self):
                return NovaDesktop._copy_gallery_path(self)
            def attributes(self, name):
                return False

        fake = FakeGallery()
        event = type("Event", (), {"keysym": "F4", "state": 0})()
        self.assertEqual(NovaDesktop._handle_memory_key(fake, event), "break")
        self.assertIsNone(fake.copied)
        self.assertIn("выбери", fake.gallery_status.text)
        fake.gallery_list.selection = (0,)
        self.assertEqual(NovaDesktop._handle_memory_key(fake, event), "break")
        self.assertEqual(fake.copied, str(fake.gallery_files[0].absolute()))
        self.assertIn("скопирован", fake.gallery_status.text)


class GalleryCopyFilenameTests(unittest.TestCase):
    def test_f2_copies_only_basename_without_private_folder(self):
        from nova_desktop import gallery_shortcut_action, NovaDesktop
        self.assertEqual(gallery_shortcut_action("F2", 0), "copy_filename")

        class FakeList:
            def curselection(self):
                return (0,)

        class FakeStatus:
            def config(self, **kwargs):
                self.text = kwargs["text"]

        class FakeGallery:
            gallery_list = FakeList()
            gallery_files = [Path("private") / "photos" / "erza.png"]
            visible_gallery_indices = [0]
            gallery_status = FakeStatus()
            copied = None
            def clipboard_clear(self):
                self.copied = None
            def clipboard_append(self, text):
                self.copied = text

        fake = FakeGallery()
        NovaDesktop._copy_gallery_filename(fake)
        self.assertEqual(fake.copied, "erza.png")
        self.assertNotIn("private", fake.copied)


class GalleryCopyRelativePathTests(unittest.TestCase):
    def test_f3_copies_nested_relative_path_without_private_root(self):
        from nova_desktop import gallery_shortcut_action, NovaDesktop
        self.assertEqual(gallery_shortcut_action("F3", 0), "copy_relative_path")

        class FakeList:
            selection = (0,)
            def curselection(self):
                return self.selection

        class FakeStatus:
            def config(self, **kwargs):
                self.text = kwargs["text"]

        class FakeGallery:
            current_page = "gallery"
            gallery_root = Path("private")
            gallery_files = [Path("private") / "Erza" / "image.png"]
            visible_gallery_indices = [0]
            gallery_list = FakeList()
            gallery_status = FakeStatus()
            copied = None
            def clipboard_clear(self):
                self.copied = None
            def clipboard_append(self, value):
                self.copied = value
            def _copy_gallery_relative_path(self):
                return NovaDesktop._copy_gallery_relative_path(self)
            def attributes(self, name):
                return False

        fake = FakeGallery()
        event = type("Event", (), {"keysym": "F3", "state": 0})()
        self.assertEqual(NovaDesktop._handle_memory_key(fake, event), "break")
        self.assertEqual(fake.copied, "Erza/image.png")
        self.assertNotIn("private", fake.copied)
        fake.gallery_files = [Path("outside") / "image.png"]
        fake.copied = None
        self.assertEqual(NovaDesktop._handle_memory_key(fake, event), "break")
        self.assertIsNone(fake.copied)
        self.assertIn("вне", fake.gallery_status.text)


class GalleryShortcutTests(unittest.TestCase):
    def test_ctrl_f_opens_search_and_escape_clears_it(self):
        from nova_desktop import gallery_shortcut_action
        self.assertEqual(gallery_shortcut_action("f", 0x4), "focus")
        self.assertEqual(gallery_shortcut_action("F", 0x5), "focus")
        self.assertEqual(gallery_shortcut_action("l", 0x4), "focus")
        self.assertEqual(gallery_shortcut_action("L", 0x5), "focus")
        self.assertEqual(gallery_shortcut_action("r", 0x4), "refresh")
        self.assertIsNone(gallery_shortcut_action("r", 0))
        self.assertEqual(gallery_shortcut_action("Escape", 0), "clear")
        self.assertEqual(gallery_shortcut_action("F5", 0), "refresh")
        self.assertEqual(gallery_shortcut_action("F5", 0x4), "refresh")
        self.assertEqual(gallery_shortcut_action("F6", 0), "toggle_slideshow")
        self.assertEqual(gallery_shortcut_action("F7", 0), "cycle_speed")
        self.assertEqual(gallery_shortcut_action("F8", 0), "random_image")
        self.assertEqual(gallery_shortcut_action("F9", 0), "previous_image")
        self.assertEqual(gallery_shortcut_action("F10", 0), "next_image")
        self.assertEqual(gallery_shortcut_action("F11", 0), "toggle_fullscreen")
        self.assertIsNone(gallery_shortcut_action("f", 0))
        self.assertIsNone(gallery_shortcut_action("g", 0x4))


class FullscreenShortcutTests(unittest.TestCase):
    def test_f11_toggles_back_without_requiring_a_display(self):
        from nova_desktop import NovaDesktop

        class FakeWindow:
            def __init__(self):
                self.fullscreen = False

            def attributes(self, name, value=None):
                self.assertion_name = name
                if value is not None:
                    self.fullscreen = value
                return self.fullscreen

        class FakeEvent:
            keysym = "F11"
            state = 0

        fake = FakeWindow()
        self.assertEqual(NovaDesktop._handle_memory_key(fake, FakeEvent()), "break")
        self.assertTrue(fake.fullscreen)
        self.assertEqual(NovaDesktop._handle_memory_key(fake, FakeEvent()), "break")
        self.assertFalse(fake.fullscreen)
        self.assertEqual(fake.assertion_name, "-fullscreen")


class FullscreenEscapeTests(unittest.TestCase):
    def test_escape_exits_fullscreen_without_clearing_gallery_filter(self):
        from nova_desktop import NovaDesktop

        class FakeWindow:
            current_page = "gallery"
            fullscreen = True
            cleared = False

            def attributes(self, name, value=None):
                self.assertion_name = name
                if value is not None:
                    self.fullscreen = value
                return self.fullscreen

            def _clear_gallery_filter(self):
                self.cleared = True

        class FakeEvent:
            keysym = "Escape"
            state = 0

        fake = FakeWindow()
        self.assertEqual(NovaDesktop._handle_memory_key(fake, FakeEvent()), "break")
        self.assertFalse(fake.fullscreen)
        self.assertFalse(fake.cleared)
        self.assertEqual(fake.assertion_name, "-fullscreen")


class MemoryGameTests(unittest.TestCase):
    def test_deck_contains_eight_pairs(self):
        game = MemoryGame(seed=1)
        self.assertEqual(len(game.cards), 16)
        self.assertEqual(sorted(Counter(game.cards).values()), [2] * 8)

    def test_match_is_kept_and_cannot_be_selected_again(self):
        game = MemoryGame(seed=4)
        left = 0
        right = game.cards.index(game.cards[left], 1)
        self.assertEqual(game.choose(left), "first")
        self.assertEqual(game.choose(right), "match")
        self.assertEqual(game.matched, {left, right})
        self.assertEqual(game.moves, 1)
        self.assertEqual(game.choose(left), "ignored")

    def test_mismatch_blocks_input_until_hidden(self):
        game = MemoryGame(seed=4)
        right = next(i for i in range(1, 16) if game.cards[i] != game.cards[0])
        self.assertEqual(game.choose(0), "first")
        self.assertEqual(game.choose(right), "miss")
        self.assertEqual(game.choose(15), "ignored")
        game.hide_mismatch()
        self.assertEqual(game.flipped, [])
        self.assertEqual(game.choose(0), "first")

    def test_out_of_bounds_ignored(self):
        game = MemoryGame(seed=1)
        self.assertEqual(game.choose(-1), "ignored")
        self.assertEqual(game.choose(16), "ignored")



class KeyboardControlsTests(unittest.TestCase):
    def test_all_sixteen_cards_are_reachable(self):
        keys = "123456789abcdefg"
        self.assertEqual([memory_key_to_index(key) for key in keys], list(range(16)))

    def test_non_card_keys_do_not_flip_cards(self):
        for key in ("", "Escape", "space", "0", "h", "F5"):
            self.assertIsNone(memory_key_to_index(key))
        self.assertEqual(memory_key_to_index("A"), 9)


class RestartShortcutTests(unittest.TestCase):
    def test_n_restarts_but_other_keys_do_not(self):
        self.assertTrue(is_new_game_key("n"))
        self.assertTrue(is_new_game_key("N"))
        for key in ("", "Escape", "a", "Enter", "nn"):
            self.assertFalse(is_new_game_key(key))


class RandomGalleryTests(unittest.TestCase):
    def test_random_candidates_are_unique_and_bounded(self):
        indices = random_candidate_indices(100, limit=12, rng=random.Random(7))
        self.assertEqual(len(indices), 12)
        self.assertEqual(len(set(indices)), 12)
        self.assertTrue(all(0 <= index < 100 for index in indices))

    def test_empty_or_small_gallery(self):
        self.assertEqual(random_candidate_indices(0), [])
        self.assertEqual(sorted(random_candidate_indices(3, rng=random.Random(1))), [0, 1, 2])


class NoRepeatGalleryTests(unittest.TestCase):
    def test_exhausts_gallery_before_starting_new_cycle(self):
        seen = set()
        picks = []
        for _ in range(4):
            candidates = unseen_candidate_indices(4, seen, rng=random.Random(8))
            self.assertTrue(candidates)
            chosen = candidates[0]
            self.assertNotIn(chosen, seen)
            seen.add(chosen)
            picks.append(chosen)
        self.assertEqual(set(picks), set(range(4)))
        # The next click starts a new cycle, even for a one-image folder.
        self.assertEqual(len(unseen_candidate_indices(4, seen, rng=random.Random(1))), 4)
        self.assertEqual(seen, set())

    def test_failed_candidates_are_not_retried_within_cycle(self):
        seen = set()
        first = unseen_candidate_indices(15, seen, limit=12, rng=random.Random(3))
        seen.update(first)  # All failed to decode.
        second = unseen_candidate_indices(15, seen, limit=12, rng=random.Random(4))
        self.assertEqual(len(second), 3)
        self.assertTrue(set(second).isdisjoint(first))
        self.assertEqual(unseen_candidate_indices(0, seen), [])
        self.assertEqual(unseen_candidate_indices(15, seen, limit=0), [])


class GalleryFilterTests(unittest.TestCase):
    def test_case_insensitive_filename_filter(self):
        image = Path('Моя_Эрза.PNG')
        self.assertTrue(gallery_matches_query(image, 'эрза'))
        self.assertTrue(gallery_matches_query(image, '  МОЯ  '))
        self.assertTrue(gallery_matches_query(image, ''))
        self.assertFalse(gallery_matches_query(image, 'Нами'))

    def test_multiple_words_match_regardless_of_order(self):
        image = Path('Лето_Эрза_2026.PNG')
        self.assertTrue(gallery_matches_query(image, 'эрза лето'))
        self.assertTrue(gallery_matches_query(image, '2026 ЭРЗА'))
        self.assertFalse(gallery_matches_query(image, 'эрза зима'))

    def test_search_matches_nested_folder_and_filename(self):
        root = Path('gallery')
        image = root / 'Эрза' / 'Лето' / '001.PNG'
        self.assertTrue(gallery_matches_query(image, 'эрза 001', root))
        self.assertTrue(gallery_matches_query(image, 'лето эрза', root))
        self.assertFalse(gallery_matches_query(image, 'зима', root))
        # Without a gallery root, do not accidentally search absolute paths.
        self.assertFalse(gallery_matches_query(image, 'эрза'))
        self.assertFalse(gallery_matches_query(image, 'other', Path('elsewhere')))



class FolderGalleryFilterTests(unittest.TestCase):
    def test_folder_filter_matches_only_relative_directory(self):
        root = Path('gallery')
        image = root / 'Эрза' / 'Лето' / '001.PNG'
        self.assertTrue(gallery_matches_query(image, 'folder:эрза ext:png', root))
        self.assertTrue(gallery_matches_query(image, 'folder:лето 001', root))
        self.assertFalse(gallery_matches_query(image, 'folder:001', root))
        self.assertFalse(gallery_matches_query(image, 'folder:', root))
        self.assertFalse(gallery_matches_query(image, 'folder:эрза'))

    def test_folder_filter_does_not_match_filename(self):
        root = Path('gallery')
        image = root / 'Нами' / 'Эрза.png'
        self.assertFalse(gallery_matches_query(image, 'folder:эрза', root))
        self.assertTrue(gallery_matches_query(image, 'folder:нами', root))


class FilenameGalleryFilterTests(unittest.TestCase):
    def test_name_filter_ignores_matching_folder_names(self):
        root = Path("gallery")
        file = root / "Эрза" / "001.png"
        self.assertTrue(gallery_matches_query(file, "name:001", root))
        self.assertTrue(gallery_matches_query(file, "folder:эрза name:001", root))
        self.assertFalse(gallery_matches_query(file, "name:эрза", root))
        self.assertFalse(gallery_matches_query(file, "name:", root))
        self.assertFalse(gallery_matches_query(file, "name:002", root))


class ExtensionGalleryFilterTests(unittest.TestCase):
    def test_filters_by_format_and_character(self):
        root = Path('gallery')
        image = root / 'Эрза' / '001.GIF'
        self.assertTrue(gallery_matches_query(image, 'эрза ext:gif', root))
        self.assertTrue(gallery_matches_query(image, 'ext:.gif 001', root))
        self.assertFalse(gallery_matches_query(image, 'ext:png', root))
        self.assertFalse(gallery_matches_query(image, 'ext:exe', root))
        self.assertFalse(gallery_matches_query(image, 'ext:', root))


class MultiExtensionGalleryFilterTests(unittest.TestCase):
    def test_multiple_extensions_can_be_selected_with_one_query(self):
        root = Path('gallery')
        self.assertTrue(gallery_matches_query(root / 'Эрза' / '001.PNG', 'эрза ext:png,jpg', root))
        self.assertTrue(gallery_matches_query(root / 'Эрза' / '002.JPG', 'ext:.png,.jpg', root))
        self.assertFalse(gallery_matches_query(root / 'Эрза' / '003.GIF', 'ext:png,jpg', root))

    def test_malformed_or_unsupported_formats_are_rejected(self):
        image = Path('001.png')
        for query in ('ext:', 'ext:png,', 'ext:,jpg', 'ext:png,,jpg', 'ext:exe,png'):
            self.assertFalse(gallery_matches_query(image, query), query)


class ExcludedGalleryTermsTests(unittest.TestCase):
    def test_exclusion_can_remove_unwanted_variants_without_hiding_character(self):
        root = Path('gallery')
        final = root / 'Эрза' / 'Лето' / '001.png'
        draft = root / 'Эрза' / 'Черновик' / '002.png'
        self.assertTrue(gallery_matches_query(final, 'эрза -черновик', root))
        self.assertFalse(gallery_matches_query(draft, 'эрза -черновик', root))
        self.assertFalse(gallery_matches_query(final, '-001', root))
        self.assertTrue(gallery_matches_query(final, '-002', root))
        self.assertFalse(gallery_matches_query(final, '-', root))
        self.assertFalse(gallery_matches_query(final, 'эрза -', root))
        self.assertTrue(gallery_matches_query(final, 'эрза', root))

    def test_exclusion_without_root_does_not_search_parent_paths(self):
        image = Path('Черновик') / '001.png'
        self.assertTrue(gallery_matches_query(image, '-черновик'))
        self.assertFalse(gallery_matches_query(image, '-001'))


class ExcludedStructuredGalleryFilterTests(unittest.TestCase):
    def test_excluding_formats_does_not_exclude_every_image(self):
        root = Path('gallery')
        png = root / 'Эрза' / '001.png'
        gif = root / 'Эрза' / '002.gif'
        self.assertTrue(gallery_matches_query(png, 'эрза -ext:gif', root))
        self.assertFalse(gallery_matches_query(gif, 'эрза -ext:gif', root))
        self.assertFalse(gallery_matches_query(png, '-ext:png,jpg', root))
        self.assertFalse(gallery_matches_query(png, '-ext:exe', root))
        self.assertFalse(gallery_matches_query(png, '-ext:', root))

    def test_excluding_specific_folder_or_filename(self):
        root = Path('gallery')
        final = root / 'Эрза' / 'Финал' / '001.png'
        draft = root / 'Эрза' / 'Черновик' / '001.png'
        self.assertTrue(gallery_matches_query(final, 'эрза -folder:черновик', root))
        self.assertFalse(gallery_matches_query(draft, 'эрза -folder:черновик', root))
        self.assertFalse(gallery_matches_query(final, '-name:001', root))
        self.assertTrue(gallery_matches_query(final, '-name:002', root))
        self.assertFalse(gallery_matches_query(final, '-folder:', root))
        self.assertFalse(gallery_matches_query(final, '-name:', root))
        self.assertFalse(gallery_matches_query(final, '-folder:эрза'))


class QuotedGallerySearchTests(unittest.TestCase):
    def test_quoted_folder_and_filename_filters(self):
        root = Path("gallery")
        selected = root / "Эрза Скарлет" / "Летняя форма" / "Портрет 01.png"
        other = root / "Эрза Скарлет" / "Черновик" / "Портрет 01.png"
        self.assertTrue(gallery_matches_query(selected, 'folder:"летняя форма" name:"портрет 01"', root))
        self.assertFalse(gallery_matches_query(other, 'folder:"летняя форма"', root))
        self.assertTrue(gallery_matches_query(selected, 'эрза -folder:"черновик"', root))
        self.assertFalse(gallery_matches_query(selected, '-name:"портрет 01"', root))
        self.assertFalse(gallery_matches_query(selected, 'folder:"незакрытая', root))

    def test_quoted_search_does_not_read_or_modify_images(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "Моя папка"
            folder.mkdir()
            image = folder / "001.png"
            image.write_bytes(b"unchanged")
            self.assertTrue(gallery_matches_query(image, 'folder:"моя папка"', root))
            self.assertEqual(image.read_bytes(), b"unchanged")


class CrossPlatformFolderFilterTests(unittest.TestCase):
    def test_windows_style_paths_match_folders_even_on_linux_ci(self):
        from nova_desktop import gallery_matches_query
        path = Path(r'C:\\gallery\\anime\\erza.png')
        root = Path(r'C:\\gallery')
        self.assertTrue(gallery_matches_query(path, 'folder:anime', root))
        self.assertFalse(gallery_matches_query(path, '-folder:anime', root))
        self.assertTrue(gallery_matches_query(path, 'path:anime', root))


class GalleryPathFilterTests(unittest.TestCase):
    def test_relative_path_filters_include_and_exclude_nested_images(self):
        root = Path('gallery')
        image = root / 'Эрза' / 'Канон' / '001.png'
        self.assertTrue(gallery_matches_query(image, 'path:эрза/канон', root))
        self.assertFalse(gallery_matches_query(image, 'path:эрза/пляж', root))
        self.assertFalse(gallery_matches_query(image, '-path:эрза/канон', root))
        self.assertTrue(gallery_matches_query(image, '-path:эрза/пляж', root))
        self.assertFalse(gallery_matches_query(image, 'path:', root))
        self.assertFalse(gallery_matches_query(image, '-path:', root))
        self.assertFalse(gallery_matches_query(image, 'path:эрза', None))


class NaturalGalleryOrderTests(unittest.TestCase):
    def test_numbered_files_are_sorted_numerically(self):
        self.assertEqual(sorted(['10.png', '2.png', '1.PNG'], key=natural_gallery_key),
                         ['1.PNG', '2.png', '10.png'])

    def test_scanner_orders_nested_numbered_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder in ('10', '2', '1'):
                (root / folder).mkdir()
                (root / folder / '1.png').write_bytes(b'image')
            self.assertEqual([p.parent.name for p in collect_gallery_images(root)],
                             ['1', '2', '10'])


class NestedGalleryTests(unittest.TestCase):
    def test_scans_nested_folders_without_touching_images(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sub" / "deep").mkdir(parents=True)
            first = root / "top.PNG"
            second = root / "sub" / "deep" / "photo.webp"
            first.write_bytes(b"one")
            second.write_bytes(b"two")
            (root / "sub" / "notes.txt").write_text("ignore")
            self.assertEqual(set(collect_gallery_images(root)), {first, second})
            self.assertEqual(first.read_bytes(), b"one")
            self.assertEqual(second.read_bytes(), b"two")

    def test_caps_scanned_files_and_handles_missing_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for index in range(5):
                (root / f"photo_{index}.jpg").write_bytes(b"image")
            self.assertEqual(len(collect_gallery_images(root, max_images=3)), 3)
            self.assertEqual(collect_gallery_images(root, max_images=0), [])
            self.assertEqual(collect_gallery_images(root / "missing"), [])


class GalleryImageSizeTests(unittest.TestCase):
    def test_common_phone_photos_remain_supported(self):
        self.assertFalse(is_oversized_image(8000, 6000))
        self.assertFalse(is_oversized_image(10000, 8000))

    def test_extreme_and_invalid_dimensions_are_rejected(self):
        self.assertTrue(is_oversized_image(12000, 9000))
        self.assertTrue(is_oversized_image(0, 100))
        self.assertTrue(is_oversized_image(-1, 100))



class GalleryRescanTests(unittest.TestCase):
    def test_rescan_detects_new_and_removed_files_without_changing_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = root / '001.png'
            first.write_bytes(b'first')
            self.assertEqual(collect_gallery_images(root), [first])
            second = root / '002.png'
            second.write_bytes(b'second')
            self.assertEqual(collect_gallery_images(root), [first, second])
            first.unlink()
            self.assertEqual(collect_gallery_images(root), [second])
            self.assertEqual(second.read_bytes(), b'second')



class GalleryPreviewSafetyTests(unittest.TestCase):
    def test_preview_checks_current_file_size_and_missing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            photo = root / "photo.png"
            photo.write_bytes(b"1234")
            self.assertTrue(is_safe_gallery_preview(photo, max_bytes=4))
            self.assertFalse(is_safe_gallery_preview(photo, max_bytes=3))
            self.assertFalse(is_safe_gallery_preview(photo, max_bytes=0))
            photo.unlink()
            self.assertFalse(is_safe_gallery_preview(photo, max_bytes=4))

    def test_preview_refuses_symlink_replaced_after_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "private.png"
            target.write_bytes(b"image")
            link = root / "gallery.png"
            try:
                link.symlink_to(target)
            except (OSError, NotImplementedError):
                self.skipTest("Creating symlinks is not permitted on this runner")
            self.assertFalse(is_safe_gallery_preview(link))
            self.assertEqual(target.read_bytes(), b"image")

class GalleryPermissionAndEdgeTests(unittest.TestCase):
    def test_permission_denied_gallery_root_returns_empty(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(Path, "is_dir", side_effect=PermissionError("denied")):
                self.assertEqual(collect_gallery_images(root), [])

    def test_inaccessible_child_link_metadata_does_not_hide_siblings(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            blocked = root / "blocked"
            blocked.mkdir()
            (blocked / "hidden.png").write_bytes(b"hidden")
            visible = root / "visible.png"
            visible.write_bytes(b"visible")
            original = Path.is_junction

            def is_junction(path):
                if path == blocked:
                    raise PermissionError("inaccessible link metadata")
                return original(path)

            with patch.object(Path, "is_junction", new=is_junction):
                self.assertEqual(collect_gallery_images(root), [visible])

    def test_home_end_jump_to_filtered_edges(self):
        from nova_desktop import NovaDesktop, gallery_shortcut_action
        self.assertEqual(gallery_shortcut_action("Home", 0), "first_image")
        self.assertEqual(gallery_shortcut_action("End", 0), "last_image")

        class FakeList:
            def __init__(self):
                self.selected = None
                self.seen = None

            def selection_clear(self, *args):
                self.selected = None

            def selection_set(self, index):
                self.selected = index

            def see(self, index):
                self.seen = index

        class FakeGallery:
            visible_gallery_indices = [3, 8, 11]
            gallery_list = FakeList()
            opened = 0

            def _selected_image(self):
                self.opened += 1

        fake = FakeGallery()
        self.assertEqual(NovaDesktop._jump_gallery(fake, False), "break")
        self.assertEqual(fake.gallery_list.selected, 2)
        self.assertEqual(NovaDesktop._jump_gallery(fake, True), "break")
        self.assertEqual(fake.gallery_list.selected, 0)
        self.assertEqual(fake.opened, 2)
        fake.visible_gallery_indices = []
        self.assertEqual(NovaDesktop._jump_gallery(fake, True), "break")
        self.assertEqual(fake.opened, 2)


if __name__ == "__main__":
    unittest.main()


class WindowsFolderSearchTests(unittest.TestCase):
    def test_windows_style_paths_work_in_local_gallery_filters(self):
        from nova_desktop import gallery_matches_query
        root = Path('gallery')
        picture = root / 'Art' / 'Erza' / '001.png'
        self.assertTrue(gallery_matches_query(picture, r'path:Art\Erza', root))
        self.assertTrue(gallery_matches_query(picture, r'folder:Art\Erza', root))
        self.assertTrue(gallery_matches_query(picture, r'path:"Art\Erza"', root))
        self.assertFalse(gallery_matches_query(picture, r'-path:Art\Erza', root))
        self.assertFalse(gallery_matches_query(picture, r'path:Art\Nami', root))
