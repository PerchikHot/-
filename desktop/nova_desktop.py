"""Nova Game Windows preview: offline games and local-only image gallery.

This is a separate Windows prototype, not Android feature parity.
User images are read on demand and never uploaded or modified.
"""
from __future__ import annotations

import random
import json
import math
import time
import os
import re
import shlex
from unicodedata import normalize
import threading
from queue import Empty, SimpleQueue
from datetime import date
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from PIL import Image, ImageOps, ImageTk
from daily_layout import (daily_positions, daily_challenge_code,
                          parse_daily_challenge_code, shared_challenge_summary)
from memory_stats import (default_stats_path, load_memory_stats, record_memory_win,
    save_memory_stats, daily_challenge_seed, load_daily_challenge,
    record_daily_challenge_win, load_best_score, updated_best_score, save_best_score)
from memory_session import load_session, save_session, clear_session
from match3_mission import MISSIONS, Match3Mission, SIDE as MATCH3_SIDE
from match3_campaign import load_campaign, save_win
from match3_checkpoint import clear_attempt, load_attempt, save_attempt
from gallery_favorites import favorites_file, load_favorites, save_favorites, favorite_key

BACKGROUND = "#0C0A22"
PANEL = "#271A49"
ACCENT = "#C2A0FF"
TEXT = "#F2EBFF"
SYMBOLS = ("★", "◆", "✦", "☾", "♠", "♥", "☀", "♣")
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
SLIDESHOW_DELAYS_MS = (3000, 5000, 10000)


def memory_completion_percent(matched_cards: int, pairs: int) -> int:
    """Live, platform-neutral board progress; a card pair counts once."""
    if type(pairs) is not int or pairs < 2 or pairs > 8:
        raise ValueError("Invalid memory board size")
    if type(matched_cards) is not int or matched_cards < 0:
        raise ValueError("Invalid matched card count")
    return min(100, (min(matched_cards, pairs * 2) * 100) // (pairs * 2))


def next_slideshow_delay_ms(current: int) -> int:
    """Cycle through safe, predictable intervals for the local slideshow."""
    try:
        index = SLIDESHOW_DELAYS_MS.index(current)
    except ValueError:
        return 5000
    return SLIDESHOW_DELAYS_MS[(index + 1) % len(SLIDESHOW_DELAYS_MS)]


def natural_gallery_key(name: str) -> tuple:
    """Sort 2.png before 10.png without reading image contents."""
    return tuple((1, int(part)) if part.isdecimal() else (0, part.casefold())
                 for part in re.split(r"(\d+)", name))


def _gallery_entry_order(name: str) -> tuple:
    return natural_gallery_key(name), name


def is_linked_gallery_directory(path: Path, *, on_metadata_error=None) -> bool:
    """Treat Windows junctions like symlinks to avoid leaving the chosen tree."""
    try:
        return path.is_symlink() or getattr(path, "is_junction", lambda: False)()
    except OSError:
        # Keep scanning siblings, but distinguish a skipped link from an incomplete result.
        if on_metadata_error is not None:
            on_metadata_error()
        return True


def collect_gallery_images(root: Path, max_images: int = 20_000, *, cancelled=None,
                           require_root: bool = False, on_unreadable_directory=None) -> list[Path]:
    """Include nested folders without following links or indexing endlessly."""
    if max_images <= 0:
        return []
    is_cancelled = cancelled or (lambda: False)
    if is_cancelled():
        return []
    try:
        if is_linked_gallery_directory(root) or not root.is_dir():
            raise OSError("Выбранная папка недоступна или является ссылкой.")
    except OSError:
        if require_root:
            raise
        return []

    def on_error(error):
        if require_root and (error.filename is None or Path(error.filename) == root):
            raise error
        if on_unreadable_directory is not None:
            on_unreadable_directory()

    images: list[Path] = []
    for current, dirs, files in os.walk(root, onerror=on_error, followlinks=False):
        if is_cancelled():
            return []
        # Do not follow junctions/symlinks to unrelated or cyclic directories.
        dirs[:] = sorted((d for d in dirs if not is_linked_gallery_directory(
            Path(current) / d, on_metadata_error=on_unreadable_directory)), key=_gallery_entry_order)
        for name in sorted(files, key=_gallery_entry_order):
            if is_cancelled():
                return []
            path = Path(current) / name
            if path.suffix.lower() not in IMAGE_TYPES:
                continue
            try:
                # A removed or locked file must not abort the entire scan.
                if path.is_symlink() or not path.is_file():
                    continue
            except OSError:
                continue
            images.append(path)
            if len(images) >= max_images:
                return images
    return images


def gallery_step_index(current: int | None, count: int, direction: int) -> int | None:
    """Navigate filtered images with wraparound, including page-sized jumps."""
    if count <= 0 or direction == 0:
        return None
    if current is None or not 0 <= current < count:
        return 0 if direction > 0 else count - 1
    return (current + direction) % count


def gallery_preview_is_visible(previewed: Path | None, visible: list[Path]) -> bool:
    """Keep a preview only while its file belongs to the filtered gallery."""
    return gallery_preview_index(previewed, visible) is not None


def gallery_preview_index(previewed: Path | None, visible: list[Path]) -> int | None:
    """Preserve the selected image across rescan/filter refreshes."""
    if previewed is None:
        return None
    try:
        return visible.index(previewed)
    except ValueError:
        return None


def random_candidate_indices(count: int, limit: int = 12, rng=None) -> list[int]:
    """Try distinct local files in random order, without retrying broken ones."""
    if count <= 0 or limit <= 0:
        return []
    return (rng or random).sample(range(count), min(count, limit))

def unseen_candidate_indices(count: int, seen: set[int], limit: int = 12, rng=None) -> list[int]:
    """Avoid repeats until the entire filtered gallery has been attempted.

    Failed images count as attempted, so broken files do not monopolize
    the random button. A new cycle begins only after all have been tried.
    """
    if count <= 0 or limit <= 0:
        return []
    remaining = [i for i in range(count) if i not in seen]
    if not remaining:
        seen.clear()
        remaining = list(range(count))
    return (rng or random).sample(remaining, min(limit, len(remaining)))


def gallery_matches_query(path: Path, query: str, root: Path | None = None) -> bool:
    """Search filenames and relative folder names without reading image data."""
    # A folder named after a character should be searchable even when
    # the files inside are named 001.png, 002.png, etc.
    relative = None
    if root is not None:
        try:
            relative = path.relative_to(root)
        except ValueError:
            pass
    searchable = str(relative) if relative is not None else path.name
    # Path separators differ between Windows and Linux CI; normalize only
    # the searchable representation, never the user's actual file paths.
    text = normalize("NFC", searchable).replace('\\', '/').casefold()
    # pathlib on Linux treats Windows backslashes as ordinary characters.
    # Derive the folder from normalized relative text for portable filters.
    filename_text = normalize("NFC", path.name).casefold()
    folder_text = text.rsplit('/', 1)[0] if root is not None and '/' in text else ''
    # Quoted filters support character/folder names containing spaces.
    # An unfinished quote is an invalid filter, not a match-all query.
    try:
        # Accept pasted Windows-style folder paths in path:/folder: filters.
        # Normalize only the query, never the actual filesystem paths.
        terms = shlex.split(normalize("NFC", query).casefold().replace('\\', '/'))
    except ValueError:
        return False
    for word in terms:
        # Exclude a format explicitly. Plain '-ext:gif' cannot be treated as
        # text because the filename normally contains no 'ext:' substring.
        if word.startswith('-ext:'):
            formats = word[5:].split(',')
            extensions = {f".{part.lstrip('.')}" for part in formats}
            if (any(not part or part == '.' for part in formats)
                    or not extensions.issubset(IMAGE_TYPES)):
                return False
            if path.suffix.casefold() in extensions:
                return False
            continue
        if word.startswith('-path:'):
            # A comma-separated list excludes any matching relative path.
            excluded_paths = word[6:].split(',')
            if (relative is None or not all(excluded_paths)
                    or any(part in text for part in excluded_paths)):
                return False
            continue
        if word.startswith('path:'):
            # Match any supplied relative path, preserving AND across filters.
            included_paths = word[5:].split(',')
            if (relative is None or not all(included_paths)
                    or not any(part in text for part in included_paths)):
                return False
            continue
        if word.startswith('-folder:'):
            excluded_folders = word[8:].split(',')
            if (relative is None or not all(excluded_folders)
                    or any(folder in folder_text for folder in excluded_folders)):
                return False
            continue
        if word.startswith('-name:'):
            excluded_names = word[6:].split(',')
            if (not all(excluded_names)
                    or any(name in filename_text for name in excluded_names)):
                return False
            continue
        # A leading minus excludes matching images or folders, e.g.
        # 'эрза -черновик'. Reject a lone minus instead of matching all.
        if word.startswith('-'):
            excluded = word[1:]
            if not excluded or excluded in text:
                return False
            continue
        if word.startswith('folder:'):
            # Restrict a filter to folder names, not a matching filename.
            folders = word[7:].split(',')
            if not all(folders) or not any(folder in folder_text for folder in folders):
                return False
        elif word.startswith('name:'):
            # Search the filename only; character folders are excluded.
            names = word[5:].split(',')
            if not all(names) or not any(name in filename_text for name in names):
                return False
        elif word.startswith('ext:'):
            # Accept a comma-separated set of formats, e.g. ext:png,jpg,
            # without scanning or decoding any image content.
            formats = word[4:].split(',')
            extensions = {f".{part.lstrip('.')}" for part in formats}
            if (any(not part or part == '.' for part in formats)
                    or not extensions.issubset(IMAGE_TYPES)
                    or path.suffix.casefold() not in extensions):
                return False
        elif word not in text:
            return False
    return True


def is_oversized_image(width: int, height: int, max_pixels: int = 80_000_000) -> bool:
    """Reject extreme or malformed image dimensions before full decoding."""
    return width <= 0 or height <= 0 or width * height > max_pixels

def is_safe_gallery_preview(path: Path, max_bytes: int = 128 * 1024 * 1024) -> bool:
    """Recheck files before opening: a scanned file may have been replaced.

    Avoid reading symlink targets outside the chosen folder or oversized
    files that would consume excessive memory. This never modifies photos.
    """
    if max_bytes <= 0:
        return False
    try:
        return (not path.is_symlink() and path.is_file()
                and path.stat().st_size <= max_bytes)
    except OSError:
        # Files can disappear or become unreadable after the gallery scan.
        return False



def load_gallery_preview(source: Image.Image, size=(900, 650)) -> Image.Image:
    """Keep camera JPEG decoding proportional to the oriented preview."""
    if is_oversized_image(*source.size):
        raise ValueError("Изображение слишком большое для предпросмотра")
    if source.format == "JPEG" and source.mode in ("RGB", "L"):
        orientation = source.getexif().get(274)
        source.draft(source.mode, size[::-1] if orientation in (5, 6, 7, 8) else size)
    image = ImageOps.exif_transpose(source)
    image.thumbnail(size, Image.Resampling.LANCZOS)
    return image.convert("RGBA")


def memory_key_to_index(key: str) -> int | None:
    """Map 1–9 and A–G to the sixteen cards, without touching gallery keys."""
    normalized = key.lower()
    if normalized in "123456789" and len(normalized) == 1:
        return int(normalized) - 1
    if len(normalized) == 1 and "a" <= normalized <= "g":
        return 9 + ord(normalized) - ord("a")
    return None


def memory_grid_next_index(index: int, key: str, count: int, columns: int) -> int:
    """Navigate a card grid without wrapping into another row by accident.

    Arrow keys never flip a card; Enter activates the currently focused card.
    This pure helper is shared by every Windows memory difficulty.
    """
    if (type(index) is not int or type(count) is not int or
            type(columns) is not int or count < 1 or columns < 1 or
            not 0 <= index < count):
        raise ValueError("Invalid memory grid position")
    row, column = divmod(index, columns)
    if key == "Left" and column > 0:
        return index - 1
    if key == "Right" and column + 1 < columns and index + 1 < count:
        return index + 1
    if key == "Up" and row > 0:
        return index - columns
    if key == "Down" and index + columns < count:
        return index + columns
    return index


def is_new_game_key(key: str) -> bool:
    """Restart only from the memory tab; ignore unrelated shortcuts."""
    return key.lower() == "n"


class MemoryGame:
    """State machine kept independent of tkinter for deterministic tests."""

    def __init__(self, seed: int | None = None, perfect_mode: bool = False,
                 pair_count: int = 8, move_limit: int | None = None,
                  time_limit_seconds: int | None = None, clock=None):
        self.perfect_mode = perfect_mode
        self.failed = False
        if pair_count not in (2, 4, 6, 8):
            raise ValueError("Unsupported memory difficulty")
        if move_limit is not None and (type(move_limit) is not int or move_limit < pair_count):
            raise ValueError('Move limit must allow at least one move per pair')
        self.move_limit = move_limit
        if time_limit_seconds is not None and (
                type(time_limit_seconds) is not int or not 10 <= time_limit_seconds <= 600):
            raise ValueError("Time trial must last between 10 and 600 seconds")
        self._clock = clock or time.monotonic
        self._paused_at: float | None = None
        self.deadline = (self._clock() + time_limit_seconds
                         if time_limit_seconds is not None else None)
        self.cards = list(SYMBOLS[:pair_count]) * 2
        self._rng = random.Random(seed)
        self._rng.shuffle(self.cards)
        self.matched: set[int] = set()
        self.flipped: list[int] = []
        self.moves = 0
        self.hints_used = 0
        self.hint_indices: set[int] = set()
        self._hinted_pairs: set[tuple[int, int]] = set()
        self.match_streak = 0
        self.best_streak = 0
        # In-round points reward consecutive correct pairs; never persisted
        # or mixed with the existing unassisted move records.
        self.score = 0

    def completion_stars(self) -> int:
        """Rate a finished board by efficiency; never affects saved records."""
        if self.failed or len(self.matched) != len(self.cards):
            return 0
        pairs = len(self.cards) // 2
        # A revealed pair gives an advantage. Show a practice star rather
        # than a misleading perfect rating; record eligibility is unchanged.
        if self.hints_used:
            return 1
        if self.moves == pairs:
            return 3
        if self.moves <= pairs * 2:
            return 2
        return 1

    def completion_accuracy(self) -> int:
        """Successful pair attempts / all pair attempts, completed boards only."""
        if self.failed or len(self.matched) != len(self.cards):
            return 0
        pairs = len(self.cards) // 2
        if self.moves < pairs:
            return 0
        return min(100, (pairs * 100 + self.moves // 2) // self.moves)

    def pause_timer(self) -> None:
        """Suspend a time trial while the Windows window is minimized."""
        if (self.deadline is None or self._paused_at is not None or
                self.failed or len(self.matched) == len(self.cards)):
            return
        if self.expire_if_needed():
            return
        self._paused_at = self._clock()

    def resume_timer(self) -> None:
        """Shift the deadline once; repeated Map events never add free time."""
        if self._paused_at is None:
            return
        if self.deadline is not None:
            self.deadline += max(0.0, self._clock() - self._paused_at)
        self._paused_at = None

    def remaining_seconds(self) -> int | None:
        if self.deadline is None:
            return None
        current = self._paused_at if self._paused_at is not None else self._clock()
        return max(0, math.ceil(self.deadline - current))

    def expire_if_needed(self) -> bool:
        """Time trial ends without awarding records or changing saved data."""
        if (self.failed or self.deadline is None or self._paused_at is not None
                or len(self.matched) == len(self.cards)):
            return False
        if self._clock() >= self.deadline:
            self.failed = True
            self.flipped.clear()
            self.hint_indices.clear()
            return True
        return False

    def peek_pair(self) -> tuple[int, int] | None:
        """Reveal one unmatched pair, at most twice per game.

        Hints are never counted as record-eligible wins. A pending mismatch
        cannot be bypassed by requesting a hint.
        """
        if self.perfect_mode or self.move_limit is not None or self.deadline is not None or self.expire_if_needed() or self._paused_at is not None or self.failed or self.hints_used >= 2 or self.flipped or self.hint_indices:
            return None
        available = []
        for index, symbol in enumerate(self.cards):
            if index in self.matched:
                continue
            partner = next((j for j in range(index + 1, len(self.cards))
                            if j not in self.matched and self.cards[j] == symbol), None)
            if partner is not None:
                available.append((index, partner))
        if not available:
            return None
        # Previously hints always exposed the first unmatched symbol, making
        # repeated games predictable. Use the round RNG for fair, seeded
        # selection while preserving the two-hint quota and save format.
        # The second hint should teach a NEW pair when another unmatched
        # pair exists. Repeated hints used to waste the player's last hint.
        unseen = [pair for pair in available if pair not in self._hinted_pairs]
        chosen = self._rng.choice(unseen or available)
        self._hinted_pairs.add(chosen)
        self.hints_used += 1
        # A revealed pair is assistance: break the live combo before the
        # next match, but preserve earned points and the best streak HUD.
        self.match_streak = 0
        self.hint_indices = set(chosen)
        return chosen

    def hide_hint(self) -> None:
        self.hint_indices.clear()

    def choose(self, index: int) -> str:
        if self.expire_if_needed():
            return 'lost'
        if self.failed or self._paused_at is not None or self.hint_indices or type(index) is not int or index not in range(len(self.cards)) or index in self.matched:
            return "ignored"
        if index in self.flipped or len(self.flipped) >= 2:
            return "ignored"
        self.flipped.append(index)
        if len(self.flipped) == 1:
            return "first"
        self.moves += 1
        left, right = self.flipped
        if self.cards[left] == self.cards[right]:
            self.matched.update((left, right))
            self.match_streak += 1
            self.best_streak = max(self.best_streak, self.match_streak)
            self.score += 100 + 25 * (self.match_streak - 1)
            self.flipped.clear()
            if len(self.matched) == len(self.cards):
                return 'win'
            if self.move_limit is not None and self.moves >= self.move_limit:
                self.failed = True
                return 'lost'
            return 'match'
        self.match_streak = 0
        if self.perfect_mode or (self.move_limit is not None and self.moves >= self.move_limit):
            self.failed = True
            return "lost"
        return "miss"

    def hide_mismatch(self) -> None:
        if len(self.flipped) == 2:
            self.flipped.clear()


def gallery_shortcut_action(keysym: str, state: int) -> str | None:
    """Windows-friendly gallery shortcuts, independent of focused widget."""
    if keysym.lower() in ("f", "l") and state & 0x4:  # Tk ControlMask
        return "focus"
    if keysym.lower() == "r" and state & 0x4:
        return "refresh"
    if keysym.lower() == "o" and state & 0x4:
        return "choose_folder"
    if keysym == "Escape":
        return "clear"
    if keysym == "F2":
        return "copy_filename"
    if keysym == "F3":
        return "copy_relative_path"
    if keysym == "F4":
        return "copy_path"
    if keysym == "F5":
        return "refresh"
    if keysym == "F6":
        return "toggle_slideshow"
    if keysym == "F7":
        return "cycle_speed"
    if keysym == "F8":
        return "random_image"
    if keysym == "F9":
        return "previous_image"
    if keysym == "F10":
        return "next_image"
    if keysym == "F11":
        return "toggle_fullscreen"
    if keysym == "Prior":  # PageUp in Tk
        return "previous_page"
    if keysym == "Next":  # PageDown in Tk
        return "next_page"
    if keysym == "Home":
        return "first_image"
    if keysym == "End":
        return "last_image"
    return None


class NovaDesktop(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Nova Game — Windows Preview")
        self.geometry("1080x720")
        self.minsize(800, 560)
        self.configure(bg=BACKGROUND)
        self.pair_count = 8
        self.last_memory_seed = random.SystemRandom().randrange(1 << 63)
        self.practice_replay = False
        self.game = MemoryGame(seed=self.last_memory_seed, pair_count=self.pair_count)
        self.match3_game = None
        self.match3_index = None
        self.match3_save_failed = False
        self.match3_new_record = False
        self.match3_checkpoint_failed = False
        self.base_stats_path = default_stats_path()
        self.match3_campaign_path = self.base_stats_path.with_name("match3_campaign.json")
        self.match3_checkpoint_path = self.base_stats_path.with_name("match3_current_attempt.json")
        self.match3_completed, self.match3_best = load_campaign(self.match3_campaign_path)
        self.session_path = self.base_stats_path.with_name("current_memory_session.json")
        self.stats_path = self.base_stats_path
        self.memory_stats = load_memory_stats(self.stats_path)
        self.score_path = self.stats_path.with_name('normal_best_score.json')
        self.best_normal_score = load_best_score(self.score_path)
        self.perfect_path = self.stats_path.with_name("perfect_challenge.json")
        self.perfect_stats = load_memory_stats(self.perfect_path)
        self.perfect_mode = False
        self.move_limit_mode = False
        self.time_trial_mode = False
        self.daily_mode = False
        self.shared_challenge_day = None  # Imported boards are practice-only.
        self.daily_day = date.today().isoformat()
        self.daily_path = self.stats_path.with_name("daily_challenge.json")
        self.daily_stats = load_daily_challenge(self.daily_path, self.daily_day, self.pair_count)
        self.buttons: list[tk.Button] = []
        self.gallery_files: list[Path] = []
        self._gallery_keys: dict[Path, str] = {}
        self.gallery_root: Path | None = None
        self._gallery_requested_root: Path | None = None
        self._gallery_scan_results = SimpleQueue()
        self._gallery_scan_serial = 0
        self._gallery_scan_active = None
        self._gallery_scan_pending = None
        self._gallery_scan_job = None
        self._gallery_scan_note = ""
        self.bind("<Destroy>", self._stop_gallery_scan_on_destroy, add="+")
        self.visible_gallery_indices: list[int] = []
        self._seen_random_indices: set[int] = set()
        self.gallery_filter = tk.StringVar()
        self.gallery_filter.trace_add("write", self._gallery_filter_changed)
        self.favorites_path = favorites_file()
        self.favorites = load_favorites(self.favorites_path)
        self.favorites_only = False
        self.gallery_photo = None
        self._previewed_path: Path | None = None
        self._pending_hide = None
        self._pending_hint = None
        self._slideshow_job = None
        self.slideshow_enabled = False
        self.slideshow_delay_ms = 5000
        self.reaction_running = False
        self.reaction_deadline = 0.0
        self.reaction_score = 0
        self.reaction_misses = 0
        self.reaction_target = None
        self.reaction_job = None
        self.reaction_best_path = self.stats_path.with_name('reaction_best.json')
        self.reaction_best = self._load_reaction_best()
        self.reaction_records = self._load_reaction_records()
        self.reaction_paused = False
        self.reaction_pause_started = 0.0
        self.reaction_mode = tk.StringVar(value="Классика")
        self.reaction_combo = 0
        self.reaction_max_combo = 0
        self.reaction_points = 0
        self.reaction_started_at = 0.0
        self.reaction_last_move = 0.0
        self.reaction_velocity = (0.0, 0.0)
        self._build()
        self.bind("<KeyPress>", self._handle_memory_key)
        # Minimized Windows windows must not silently consume a timed round.
        # The clock resumes from the same remaining time when restored.
        self.bind("<Unmap>", lambda _event: self.game.pause_timer())
        self.bind("<Map>", lambda _event: self.game.resume_timer())
        self.after(250, self._tick_time_trial)
        self.after(0, self._offer_resume_session)

    def _offer_resume_session(self):
        """Offer to resume an unfinished ordinary board after a restart."""
        game = load_session(self.session_path, MemoryGame, SYMBOLS)
        if game is None or game.moves <= 0:
            return
        if not messagebox.askyesno("Продолжить Nova?",
                f"Найдена сохранённая партия: {len(game.matched) // 2}/"
                f"{len(game.cards) // 2} пар, {game.moves} ходов.\n"
                "Продолжить с того же места?", parent=self):
            clear_session(self.session_path)
            return
        self._set_pair_count(len(game.cards) // 2, start_new_game=False)
        self.game = game
        self.practice_replay = False
        self._show("memory")

    def _persist_session(self):
        """Save only ordinary unfinished rounds; never store private gallery."""
        if (self.daily_mode or self.perfect_mode or self.move_limit_mode or
                self.time_trial_mode or self.practice_replay or
                self.game.failed or self.game.moves <= 0 or
                len(self.game.matched) == len(self.game.cards)):
            clear_session(self.session_path)
            return
        try:
            save_session(self.session_path, self.game, SYMBOLS)
        except (OSError, ValueError):
            # A read-only profile must not interrupt an active round.
            pass

    def _label(self, parent, title, size=13):
        return tk.Label(parent, text=title, bg=BACKGROUND, fg=TEXT,
                        font=("Segoe UI", size))

    def _button(self, parent, title, action):
        return tk.Button(parent, text=title, command=action, bg=PANEL, fg=TEXT,
                         activebackground="#54377E", activeforeground=TEXT,
                         relief="flat", padx=14, pady=10, cursor="hand2")

    def _build(self):
        header = tk.Frame(self, bg=BACKGROUND)
        header.pack(fill="x", padx=24, pady=16)
        self._label(header, "VEYRION  /  NOVA GAME", 23).pack(side="left")
        self._label(header, "ФИОЛЕТОВЫЙ КОСМОС  •  OFFLINE", 11).pack(side="right")
        tk.Frame(self, bg=ACCENT, height=2).pack(fill="x", padx=24)
        tabs = tk.Frame(self, bg=BACKGROUND)
        tabs.pack(fill="x", padx=24)
        self._button(tabs, "Игра на память", lambda: self._show("memory")).pack(side="left", padx=4)
        self._button(tabs, "Три в ряд", lambda: self._show("match3")).pack(side="left", padx=4)
        self._button(tabs, "Моя галерея", lambda: self._show("gallery")).pack(side="left", padx=4)
        self._button(tabs, "☄ Реакция", lambda: self._show("reaction")).pack(side="left", padx=4)
        self._button(tabs, "☄ Вызов дня", self._start_daily_today).pack(side="left", padx=4)
        self.content = tk.Frame(self, bg=BACKGROUND)
        self.content.pack(fill="both", expand=True, padx=24, pady=12)
        self._show("memory")

    def _show(self, page: str):
        # Cancel the timer before destroying the gallery widgets.
        self._stop_slideshow()
        self._stop_reaction()
        self.current_page = page
        # A delayed flip must never update widgets after switching tabs.
        if self._pending_hide is not None:
            self.after_cancel(self._pending_hide)
            self._pending_hide = None
            self.game.hide_mismatch()
        if self._pending_hint is not None:
            self.after_cancel(self._pending_hint)
            self._pending_hint = None
            self.game.hide_hint()
        self.buttons = []
        for child in self.content.winfo_children():
            child.destroy()
        if page == "memory":
            self._memory_page()
        elif page == "reaction":
            self._reaction_page()
        elif page == "match3":
            self._match3_page()
        else:
            self._gallery_page()


    def _match3_campaign_page(self):
        # An already completed stage stays available for practice.
        disk_completed, self.match3_best = load_campaign(self.match3_campaign_path)
        self.match3_completed = max(self.match3_completed, disk_completed)
        self._label(self.content, "ТРИ В РЯД: МИССИИ", 21).pack(pady=(12, 6))
        self._label(self.content, f"Пройдено: {self.match3_completed} из {len(MISSIONS)}").pack(pady=(0, 8))
        saved = load_attempt(self.match3_checkpoint_path, self.match3_completed)
        if saved is not None:
            index, game = saved
            self._label(self.content, f"Сохранена попытка: {MISSIONS[index].title} • Ходов осталось: {game.moves_left}", 11).pack()
            resume_actions = tk.Frame(self.content, bg=BACKGROUND)
            resume_actions.pack(pady=(3, 6))
            self._button(resume_actions, "Продолжить", self._resume_match3_mission).pack(side="left", padx=4)
            self._button(resume_actions, "Начать заново",
                         lambda saved_index=index: self._start_match3_mission(saved_index)).pack(side="left", padx=4)
        colors = ("◆", "●", "■", "★", "♥")
        for index, mission in enumerate(MISSIONS):
            unlocked = index <= self.match3_completed
            goals = ", ".join(f"{colors[color]} ×{goal}" for color, goal in mission.goals)
            button = self._button(self.content, f"{index + 1}. {mission.title}",
                                  lambda i=index: self._start_match3_mission(i))
            button.config(state=tk.NORMAL if unlocked else tk.DISABLED, width=34,
                          disabledforeground="#AAA0BC")
            button.pack(pady=(8, 0))
            state = "Пройдена • можно переиграть" if index < self.match3_completed else (
                "Доступна" if unlocked else "Закрыта • пройди предыдущую")
            best = self.match3_best[index]
            record = f" • Рекорд: {best}" if best is not None else ""
            self._label(self.content, f"{goals} • {mission.moves} ходов • {state}{record}", 11).pack()

    def _confirm_match3_discard(self, title):
        staged = load_attempt(self.match3_checkpoint_path, self.match3_completed)
        live = self.match3_game
        has_moves = (live is not None and live.outcome == "playing" and
                     bool(live.replay_checkpoint()))
        if staged is None and not has_moves:
            return True
        if not messagebox.askyesno(title,
                "Ходы этой попытки будут сброшены. Открытые миссии сохранятся.",
                parent=self):
            return False
        try:
            clear_attempt(self.match3_checkpoint_path)
        except OSError:
            messagebox.showerror("Сохранение", "Не удалось сбросить текущую попытку.", parent=self)
            return False
        return True

    def _resume_match3_mission(self):
        saved = load_attempt(self.match3_checkpoint_path, self.match3_completed)
        if saved is None:
            self._show("match3")
            return
        self.match3_index, self.match3_game = saved
        self.match3_save_failed = False
        self.match3_new_record = False
        self.match3_checkpoint_failed = False
        self._show("match3")

    def _start_match3_mission(self, index):
        if not 0 <= index < len(MISSIONS) or index > self.match3_completed:
            return
        if not self._confirm_match3_discard("Начать миссию заново?"):
            return
        self.match3_index = index
        self.match3_game = Match3Mission(mission=MISSIONS[index])
        self.match3_save_failed = False
        self.match3_new_record = False
        self.match3_checkpoint_failed = False
        self._show("match3")

    def _return_to_match3_campaign(self):
        game = self.match3_game
        if game is not None and game.outcome == "playing" and game.replay_checkpoint():
            try:
                save_attempt(self.match3_checkpoint_path, self.match3_index,
                             self.match3_completed, game)
            except (OSError, ValueError):
                self.match3_checkpoint_failed = True
                self._match3_render("Остались в миссии. Нажми «К СПИСКУ МИССИЙ», чтобы повторить сохранение.")
                return
        self.match3_checkpoint_failed = False
        self.match3_index = None
        self.match3_game = None
        self._show("match3")

    def _match3_page(self):
        if self.match3_game is None:
            self._match3_campaign_page()
            return
        self.match3_selected = None
        self.match3_hint_tiles = ()
        self.match3_pointer_origin = None
        mission = MISSIONS[self.match3_index]
        self._label(self.content, mission.title.upper(), 21).pack(pady=(3, 4))
        self.match3_goal = self._label(self.content, "", 13)
        self.match3_goal.pack()
        board = tk.Frame(self.content, bg=BACKGROUND)
        board.pack(pady=(8, 4))
        self.match3_tiles = []
        for index in range(MATCH3_SIDE * MATCH3_SIDE):
            tile = tk.Button(board, font=("Segoe UI Symbol", 18, "bold"),
                             width=4, height=1, relief="flat", bd=1, padx=0, pady=0,
                             fg=TEXT, activeforeground=TEXT, disabledforeground=TEXT,
                             cursor="hand2", command=lambda i=index: self._match3_select(i))
            tile.grid(row=index // MATCH3_SIDE, column=index % MATCH3_SIDE, padx=2, pady=2)
            for key in ("Left", "Right", "Up", "Down"):
                tile.bind(f"<{key}>", lambda event, i=index: self._match3_navigate(i, event.keysym))
            for key in ("Return", "space"):
                tile.bind(f"<{key}>", lambda _event, i=index: self._match3_keyboard_select(i))
            tile.bind("<ButtonPress-1>", lambda event, i=index: self._match3_pointer_press(event, i))
            tile.bind("<ButtonRelease-1>", self._match3_pointer_release)
            self.match3_tiles.append(tile)
        self._label(self.content, "Перетащи соседний камень или выбери два кликами", 10).pack()
        self._label(self.content, "Стрелки: перемещение • Enter или пробел: выбрать • Выход к списку сохраняет ходы", 10).pack()
        tools = tk.Frame(self.content, bg=BACKGROUND)
        tools.pack()
        self.match3_hint_button = self._button(tools, "ПОДСКАЗКА", self._match3_hint)
        self.match3_hint_button.pack(side="left", padx=4)
        self._button(tools, "НАЧАТЬ ЗАНОВО", self._match3_restart).pack(side="left", padx=4)
        self._button(tools, "К СПИСКУ МИССИЙ", self._return_to_match3_campaign).pack(side="left", padx=4)
        self.match3_status = self._label(self.content, "", 11)
        self.match3_status.pack(pady=(5, 0))
        self._match3_render()

    def _match3_render(self, message="Выбирай соседние камни, чтобы собрать линию из трёх."):
        game = self.match3_game
        playing = game.outcome == "playing"
        symbols = ("◆", "●", "■", "★", "♥")
        colors = ("#25569A", "#654099", "#29725C", "#805016", "#96365E")
        names = ("Синие ромбы", "Фиолетовые сферы", "Зелёные кристаллы",
                 "Золотые звёзды", "Розовые сердца")
        goals = "   •   ".join(
            f"{symbols[color]} {names[color]}: {min(done, target)}/{target}"
            for color, done, target in game.goal_progress)
        self.match3_goal.config(text=f"{goals}    •    Ходов осталось: {game.moves_left}")
        if game.outcome == "won":
            used = MISSIONS[self.match3_index].moves - game.moves_left
            message = f"Миссия пройдена за {used} ходов."
            if self.match3_save_failed:
                message += " Не удалось сохранить результат."
            elif self.match3_new_record:
                message += " Новый рекорд!"
            else:
                best = self.match3_best[self.match3_index]
                if best is not None:
                    message += f" Рекорд: {best}."
        elif game.outcome == "lost":
            message = "Ходы закончились. Можно начать заново."
        if self.match3_checkpoint_failed:
            if playing:
                message += "\nНе удалось сохранить попытку. Эти ходы могут не восстановиться."
            else:
                message += "\nНе удалось убрать старое сохранение попытки."
        self.match3_status.config(text=message)
        next_index = self.match3_index + 1
        if (game.outcome == "won" and next_index < len(MISSIONS)
                and next_index <= self.match3_completed):
            self.match3_hint_button.config(text="СЛЕДУЮЩАЯ МИССИЯ", state=tk.NORMAL,
                command=lambda i=next_index: self._start_match3_mission(i))
        else:
            self.match3_hint_button.config(text="ПОДСКАЗКА", command=self._match3_hint,
                state=tk.NORMAL if playing else tk.DISABLED)
        for index, color in enumerate(game.board):
            chosen = index == self.match3_selected or index in self.match3_hint_tiles
            self.match3_tiles[index].config(
                text=symbols[color], bg=colors[color], activebackground=colors[color],
                relief="solid" if chosen else "flat",
                highlightthickness=2, highlightbackground=ACCENT if chosen else BACKGROUND,
                highlightcolor="#FFFFFF",
                state=tk.NORMAL if playing else tk.DISABLED)

    def _match3_navigate(self, index, key):
        if self.match3_game.outcome != "playing":
            return "break"
        dx, dy = {"Left": (-1, 0), "Right": (1, 0), "Up": (0, -1),
                  "Down": (0, 1)}[key]
        row, column = divmod(index, MATCH3_SIDE)
        row = min(MATCH3_SIDE - 1, max(0, row + dy))
        column = min(MATCH3_SIDE - 1, max(0, column + dx))
        self.match3_tiles[row * MATCH3_SIDE + column].focus_set()
        return "break"

    def _match3_keyboard_select(self, index):
        self._match3_select(index)
        # Prevent Tk's built-in space handler from selecting a second time.
        return "break"

    def _match3_pointer_press(self, event, index):
        if self.match3_game.outcome == "playing":
            self.match3_pointer_origin = index
            event.widget.focus_set()
        return "break"

    def _match3_pointer_release(self, event):
        # Tk delivers the release to the original button after a drag. Look
        # up the widget under the actual pointer without relying on that grab.
        origin, self.match3_pointer_origin = self.match3_pointer_origin, None
        if origin is None or self.match3_game.outcome != "playing":
            return "break"
        target_widget = self.winfo_containing(event.x_root, event.y_root)
        if target_widget not in self.match3_tiles:
            return "break"
        target = self.match3_tiles.index(target_widget)
        if target == origin:
            self._match3_select(target)
        elif (abs(origin // MATCH3_SIDE - target // MATCH3_SIDE) +
              abs(origin % MATCH3_SIDE - target % MATCH3_SIDE) == 1):
            self.match3_selected = origin
            self._match3_select(target)
            self.match3_tiles[target].focus_set()
        # Do not also invoke Tk's default Button release handler.
        return "break"

    def _match3_select(self, index):
        if self.match3_game.outcome != "playing":
            return
        previous = self.match3_selected
        self.match3_hint_tiles = ()
        if previous == index:
            self.match3_selected = None
            self._match3_render()
            return
        adjacent = (previous is not None and
                    abs(previous // MATCH3_SIDE - index // MATCH3_SIDE) +
                    abs(previous % MATCH3_SIDE - index % MATCH3_SIDE) == 1)
        if not adjacent:
            self.match3_selected = index
            self._match3_render("Выбери соседний камень для обмена.")
            return
        self.match3_selected = None
        move = self.match3_game.play(previous, index)
        if move.accepted:
            if self.match3_game.outcome == "won":
                used = MISSIONS[self.match3_index].moves - self.match3_game.moves_left
                try:
                    self.match3_completed, self.match3_best, self.match3_new_record = save_win(
                        self.match3_campaign_path, self.match3_completed, self.match3_index, used)
                except (OSError, ValueError):
                    self.match3_save_failed = True
            try:
                if self.match3_game.outcome == "playing":
                    save_attempt(self.match3_checkpoint_path, self.match3_index,
                                 self.match3_completed, self.match3_game)
                else:
                    clear_attempt(self.match3_checkpoint_path)
                self.match3_checkpoint_failed = False
            except (OSError, ValueError):
                self.match3_checkpoint_failed = True
        self._match3_render(
            "Нет комбинации: ход не потрачен." if not move.accepted else
            "Комбинаций больше не было: поле перемешано бесплатно." if move.shuffled else
            f"Каскад: {move.waves} комбинации подряд!" if move.waves > 1 else
            "Комбинация засчитана.")

    def _match3_hint(self):
        self.match3_selected = None
        self.match3_hint_tiles = self.match3_game.hint() or ()
        self._match3_render("Поменяй местами две отмеченные клетки.")

    def _match3_restart(self):
        if not self._confirm_match3_discard("Начать миссию заново?"):
            return
        self.match3_game = Match3Mission(mission=MISSIONS[self.match3_index])
        self.match3_save_failed = False
        self.match3_new_record = False
        self.match3_checkpoint_failed = False
        self.match3_selected = None
        self.match3_hint_tiles = ()
        self.match3_pointer_origin = None
        self._match3_render()

    def _load_reaction_best(self):
        """Local-only record. A malformed or old file never blocks startup."""
        try:
            payload = json.loads(self.reaction_best_path.read_text(encoding="utf-8"))
            value = payload.get("best", 0)
            return value if type(value) is int and 0 <= value <= 10000 else 0
        except (OSError, ValueError, AttributeError, TypeError):
            return 0

    def _load_reaction_records(self):
        """Load separate best scores, keeping compatibility with old saves."""
        try:
            payload = json.loads(self.reaction_best_path.read_text(encoding="utf-8"))
            records = payload.get("mode_records", {})
            if not isinstance(records, dict):
                return {}
            return {mode: value for mode, value in records.items()
                    if mode in ("Классика", "Комета", "Шторм")
                    and type(value) is int and 0 <= value <= 1000000}
        except (OSError, ValueError, AttributeError, TypeError):
            return {}

    def _save_reaction_best(self):
        """Replace the record atomically; never touch memory-game saves."""
        temp = self.reaction_best_path.with_suffix(".tmp")
        try:
            self.reaction_best_path.parent.mkdir(parents=True, exist_ok=True)
            temp.write_text(json.dumps(
                {"best": self.reaction_best, "mode_records": self.reaction_records},
                ensure_ascii=False), encoding="utf-8")
            os.replace(temp, self.reaction_best_path)
        except OSError:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass

    def _toggle_reaction_pause(self, event=None):
        """Pause the clock and moving target without losing the current round."""
        if not self.reaction_running or self.current_page != "reaction":
            return
        now = time.monotonic()
        if self.reaction_paused:
            elapsed = now - self.reaction_pause_started
            self.reaction_deadline += elapsed
            self.reaction_started_at += elapsed
            self.reaction_last_move = now
            self.reaction_paused = False
            self.reaction_canvas.delete("pause_overlay")
        else:
            self.reaction_paused = True
            self.reaction_pause_started = now
            self.reaction_canvas.create_rectangle(
                0, 0, self.reaction_canvas.winfo_width(),
                self.reaction_canvas.winfo_height(), fill="#170E35",
                stipple="gray50", outline="", tags="pause_overlay")
            self.reaction_canvas.create_text(
                self.reaction_canvas.winfo_width() // 2,
                self.reaction_canvas.winfo_height() // 2,
                text="ПАУЗА\\nНажмите P или кнопку",
                fill=TEXT, font=("Segoe UI", 20, "bold"),
                tags="pause_overlay")
        self.reaction_pause_button.config(
            text="Продолжить (P)" if self.reaction_paused else "Пауза (P)")
        self._reaction_render_status()

    def _stop_reaction(self):
        self.reaction_running = False
        self.reaction_paused = False
        if self.reaction_job is not None:
            try:
                self.after_cancel(self.reaction_job)
            except (ValueError, tk.TclError):
                pass
            self.reaction_job = None

    def _reaction_page(self):
        """Playable 30-second target challenge, with a persistent local record."""
        self._label(self.content, "☄ КОСМИЧЕСКАЯ РЕАКЦИЯ", 22).pack(pady=(8, 6))
        self._label(self.content, "Три режима: классика, движущаяся комета и "
                    "ускоряющийся шторм. Комбо увеличивает очки.", 12).pack(pady=(0, 8))
        modes = tk.Frame(self.content, bg=BACKGROUND)
        modes.pack(pady=5)
        for name in ("Классика", "Комета", "Шторм"):
            tk.Radiobutton(modes, text=name, variable=self.reaction_mode,
                value=name, command=self._reaction_mode_changed,
                bg=BACKGROUND, fg=TEXT, selectcolor=PANEL,
                activebackground=BACKGROUND, activeforeground=ACCENT,
                font=("Segoe UI", 11)).pack(side="left", padx=12)
        self.reaction_status = self._label(self.content, "", 14)
        self.reaction_status.pack(pady=6)
        controls = tk.Frame(self.content, bg=BACKGROUND)
        controls.pack(pady=8)
        self._button(controls, "Начать новый раунд", self._start_reaction).pack(side="left", padx=6)
        self.reaction_pause_button = self._button(controls, "Пауза (P)",
                                                  self._toggle_reaction_pause)
        self.reaction_pause_button.pack(side="left", padx=6)
        self.reaction_canvas = tk.Canvas(self.content, bg="#170E35",
            highlightthickness=2, highlightbackground=ACCENT, height=360)
        self.reaction_canvas.pack(fill="both", expand=True, padx=16, pady=12)
        self.reaction_canvas.bind("<Button-1>", self._reaction_click)
        self.reaction_canvas.bind("<KeyPress-p>", self._toggle_reaction_pause)
        self.reaction_canvas.bind("<KeyPress-P>", self._toggle_reaction_pause)
        self.reaction_canvas.configure(takefocus=1)
        self._reaction_render_status()

    def _reaction_mode_changed(self):
        self._stop_reaction()
        self.reaction_canvas.delete("all")
        self.reaction_target = None
        self.reaction_score = 0
        self.reaction_misses = 0
        self.reaction_combo = 0
        self.reaction_points = 0
        self.reaction_pause_button.config(text="Пауза (P)")
        self._reaction_render_status(30)

    def _reaction_render_status(self, remaining=None):
        if self.current_page != "reaction":
            return
        if remaining is None:
            clock = self.reaction_pause_started if self.reaction_paused else time.monotonic()
            remaining = max(0, math.ceil(self.reaction_deadline - clock)) if self.reaction_running else 30
        self.reaction_status.config(text=(
            f"Время: {remaining}с   •   Попадания: {self.reaction_score}   •   "
            f"Промахи: {self.reaction_misses}   •   Комбо: x{self.reaction_combo}   •   "
            f"Очки: {self.reaction_points}   •   Рекорд режима: "
            f"{self.reaction_records.get(self.reaction_mode.get(), 0)}"))

    def _start_reaction(self):
        self._stop_reaction()
        # The canvas belongs to this round: old pause/results must not cover the next one.
        self.reaction_canvas.delete("all")
        self.reaction_score = 0
        self.reaction_misses = 0
        self.reaction_combo = 0
        self.reaction_max_combo = 0
        self.reaction_points = 0
        self.reaction_running = True
        self.reaction_paused = False
        self.reaction_pause_button.config(text="Пауза (P)")
        self.reaction_canvas.focus_set()
        self.reaction_started_at = time.monotonic()
        self.reaction_last_move = self.reaction_started_at
        self.reaction_deadline = self.reaction_started_at + 30.0
        self._reaction_spawn()
        self._reaction_tick()

    def _reaction_spawn(self):
        canvas = self.reaction_canvas
        canvas.update_idletasks()
        width = max(160, canvas.winfo_width())
        height = max(160, canvas.winfo_height())
        radius = max(18, 32 - self.reaction_score // 5)
        x = random.randint(radius + 8, max(radius + 8, width - radius - 8))
        y = random.randint(radius + 8, max(radius + 8, height - radius - 8))
        canvas.delete("target")
        canvas.create_oval(x-radius, y-radius, x+radius, y+radius,
                           fill="#D3A5FF", outline="#FFFFFF", width=3,
                           tags="target")
        canvas.create_text(x, y, text="✦", fill="#251145",
                           font=("Segoe UI Symbol", max(15, radius)),
                           tags="target")
        self.reaction_target = (float(x), float(y), radius)
        speed = 90 + min(240, self.reaction_score * 8)
        angle = random.uniform(0, math.tau)
        self.reaction_velocity = (math.cos(angle) * speed,
                                  math.sin(angle) * speed)
        self.reaction_last_move = time.monotonic()

    def _reaction_animate(self, now):
        """Move the target with wall reflection; no background threads."""
        if self.reaction_target is None or self.reaction_mode.get() == "Классика":
            return
        dt = min(0.1, max(0.0, now - self.reaction_last_move))
        self.reaction_last_move = now
        x, y, radius = self.reaction_target
        vx, vy = self.reaction_velocity
        factor = (1.0 + min(1.5, (now-self.reaction_started_at)/20.0)
                  if self.reaction_mode.get() == "Шторм" else 1.0)
        width = max(160, self.reaction_canvas.winfo_width())
        height = max(160, self.reaction_canvas.winfo_height())
        nx, ny = x + vx * dt * factor, y + vy * dt * factor
        low = radius + 6
        if nx < low or nx > width - low:
            vx = -vx
            nx = min(max(nx, low), max(low, width - low))
        if ny < low or ny > height - low:
            vy = -vy
            ny = min(max(ny, low), max(low, height - low))
        self.reaction_canvas.move("target", nx-x, ny-y)
        self.reaction_target = (nx, ny, radius)
        self.reaction_velocity = (vx, vy)

    def _reaction_click(self, event):
        if not self.reaction_running or self.reaction_paused or time.monotonic() >= self.reaction_deadline:
            return
        x, y, radius = self.reaction_target
        if (event.x-x)**2 + (event.y-y)**2 <= radius**2:
            self.reaction_score += 1
            self.reaction_combo += 1
            self.reaction_max_combo = max(self.reaction_combo,
                                           self.reaction_max_combo)
            self.reaction_points += 100 * min(5, self.reaction_combo)
            self._reaction_spawn()
        else:
            self.reaction_misses += 1
            self.reaction_combo = 0
        self._reaction_render_status()

    def _reaction_tick(self):
        self.reaction_job = None
        if not self.reaction_running or self.current_page != "reaction":
            return
        clock = self.reaction_pause_started if self.reaction_paused else time.monotonic()
        remaining = max(0, math.ceil(self.reaction_deadline - clock))
        if self.reaction_paused:
            self._reaction_render_status(remaining)
            self.reaction_job = self.after(100, self._reaction_tick)
            return
        if remaining == 0:
            self.reaction_running = False
            self.reaction_canvas.delete("target")
            self.reaction_target = None
            if (self.reaction_mode.get() == "Классика"
                    and self.reaction_score > self.reaction_best):
                self.reaction_best = self.reaction_score
                self._save_reaction_best()
            mode = self.reaction_mode.get()
            if self.reaction_points > self.reaction_records.get(mode, 0):
                self.reaction_records[mode] = self.reaction_points
                self._save_reaction_best()
            self._reaction_render_status(0)
            self.reaction_canvas.create_text(
                max(120, self.reaction_canvas.winfo_width() // 2),
                max(80, self.reaction_canvas.winfo_height() // 2),
                text=(f"РАУНД ЗАВЕРШЁН\\n{self.reaction_mode.get()}\\n"
                      f"{self.reaction_score} попаданий · {self.reaction_points} очков\\n"
                      f"Лучшее комбо: x{self.reaction_max_combo}"),
                fill=TEXT, font=("Segoe UI", 23, "bold"))
            return
        self._reaction_animate(time.monotonic())
        self._reaction_render_status(remaining)
        self.reaction_job = self.after(33, self._reaction_tick)

    def _memory_page(self):
        top = tk.Frame(self.content, bg=BACKGROUND)
        top.pack(fill="x", pady=(8, 4))
        # Multirow controls avoid clipping on 800px Windows screens.
        mode_row = tk.Frame(self.content, bg=BACKGROUND)
        mode_row.pack(fill="x", pady=(0, 8))
        for column in range(3):
            mode_row.grid_columnconfigure(column, weight=1, uniform="nova_mode")
        status_row = tk.Frame(self.content, bg=BACKGROUND)
        self.status = self._label(status_row, "", 12)
        self.status.config(anchor="w", justify="left", wraplength=980)
        # Visible progress bar, not only a long single-line score on small screens.
        ttk.Style(self).configure("Nova.Horizontal.TProgressbar",
            troughcolor=PANEL, background=ACCENT, thickness=12)
        self.progress = ttk.Progressbar(status_row, maximum=100,
            style="Nova.Horizontal.TProgressbar")
        self._button(top, "Новая игра", self._new_game).pack(side="right")
        self._button(top, "Повторить раскладку", self._replay_memory_board).pack(side="right", padx=6)
        self._button(top, f"Пары: {self.pair_count}", self._cycle_pairs).pack(side="right", padx=6)
        self._button(status_row, "Ввести код испытания",
                     self._open_shared_challenge).pack(side="right", padx=6)
        if self.daily_mode:
            self._button(status_row, "Копировать код испытания",
                         self._copy_daily_challenge_code).pack(side="right", padx=6)
        modes = [
            ("Обычная игра" if self.daily_mode else "Вызов дня",
             self._toggle_daily_mode),
            ("Обычная игра" if self.time_trial_mode else "На время (90с)",
             self._toggle_time_trial_mode),
            ("Без лимита" if self.move_limit_mode else "Лимит ходов",
             self._toggle_move_limit_mode),
            ("Обычная игра" if self.perfect_mode else "Без ошибок",
             self._toggle_perfect_mode),
        ]
        if not self.perfect_mode and not self.move_limit_mode and not self.time_trial_mode:
            modes.append(("Подсказка (H)", self._memory_hint))
        for index, (caption, action) in enumerate(modes):
            self._button(mode_row, caption, action).grid(
                row=index // 3, column=index % 3,
                padx=4, pady=3, sticky="ew")
        status_row.pack(fill="x", pady=(0, 8))
        self.status.pack(fill="x")
        self.progress.pack(fill="x", pady=(4, 0))
        grid = tk.Frame(self.content, bg=BACKGROUND)
        grid.pack(expand=True)
        self.buttons = []
        for i in range(len(self.game.cards)):
            button = tk.Button(
                grid, command=lambda index=i: self._flip(index),
                width=7, height=3, font=("Segoe UI Symbol", 24),
                bg=PANEL, fg=ACCENT, relief="flat",
                activebackground="#54377E", activeforeground=TEXT,
                highlightthickness=2, highlightcolor="#72d9ff",
                highlightbackground=PANEL, takefocus=True,
            )
            columns = 2 if self.pair_count == 2 else 4
            button.grid(row=i // columns, column=i % columns, padx=6, pady=6)
            self.buttons.append(button)
        self._render_memory()
        if self.buttons:
            self.buttons[0].focus_set()

    def _copy_daily_challenge_code(self):
        """Share the same daily card layout without exposing local pictures."""
        code = daily_challenge_code(self.daily_day, self.pair_count)
        self.clipboard_clear()
        self.clipboard_append(code)
        self.update_idletasks()
        self.status.config(text=f"Код раскладки скопирован: {code}")

    def _open_shared_challenge(self):
        """Start a portable board as practice; never award daily rewards."""
        code = simpledialog.askstring("NOVA • Код испытания",
                                      "Вставь код NOVA-ГГГГММДД-P6:", parent=self)
        if code is None:
            return
        try:
            day, pairs = parse_daily_challenge_code(code.strip())
        except ValueError:
            messagebox.showerror("Неверный код", "Проверь дату и количество пар (2–8).")
            return
        # Do not interrupt a live game until the player confirms the preview.
        if not messagebox.askyesno("NOVA • Подтверждение испытания",
                                   shared_challenge_summary(day, pairs), parent=self):
            return
        if pairs != self.pair_count:
            self._set_pair_count(pairs, start_new_game=False)
        self.shared_challenge_day = day
        self.daily_mode = True
        self.time_trial_mode = False
        self.move_limit_mode = False
        self.perfect_mode = False
        self._new_game()

    def _render_memory(self):
        if not self.buttons:
            return
        best = self.memory_stats["best_moves"]
        record = f"Рекорд: {best} ходов" if best is not None else "Рекорд: —"
        if self.time_trial_mode:
            wins = self.memory_stats['wins']
            mode = 'На время' + (' — время вышло' if self.game.failed else '')
            record = f'Осталось: {self.game.remaining_seconds()} с'
        elif self.move_limit_mode:
            wins = self.memory_stats['wins']
            mode = 'Лимит ходов' + (' — поражение' if self.game.failed else '')
            record = f'Лимит: {self.game.move_limit}'
        elif self.perfect_mode:
            best = self.perfect_stats["best_moves"]
            record = f"Рекорд: {best} ходов" if best is not None else "Рекорд: —"
            wins = self.perfect_stats["wins"]
            mode = "Без ошибок" + (" — поражение" if self.game.failed else "")
        elif self.daily_mode:
            daily_best = self.daily_stats["best_moves"]
            record = f"Лучший результат дня: {daily_best}" if daily_best is not None else "Рекорд дня: —"
            wins = self.daily_stats["wins"]
            mode = f"Вызов {self.daily_day}"
        else:
            wins = self.memory_stats["wins"]
            mode = "Обычная игра"
            record += f" • Рекорд очков: {self.best_normal_score}"
        if self.practice_replay:
            mode += " — тренировка (без рекордов)"
        hint_status = "Без подсказок" if self.perfect_mode or self.move_limit_mode or self.time_trial_mode else f"Подсказки: {2 - self.game.hints_used}/2"
        completion = memory_completion_percent(len(self.game.matched), self.pair_count)
        self.progress["value"] = completion
        # A numeric indicator is readable even when the Windows theme hides
        # the progress-bar fill or the user cannot distinguish its color.
        self.status.config(text=f"{mode}  •  Прогресс: {completion}%  •  Ходы: {self.game.moves}  •  Пары: {len(self.game.matched) // 2}/{self.pair_count}  •  Серия: {self.game.match_streak} (макс. {self.game.best_streak})  •  Очки: {self.game.score}  •  {hint_status}  •  Побед: {wins}  •  {record}")
        for i, button in enumerate(self.buttons):
            visible = i in self.game.flipped or i in self.game.matched or i in self.game.hint_indices
            button.config(
                text=self.game.cards[i] if visible else "?",
                bg="#225c83" if i in self.game.matched else PANEL,
                fg=TEXT if visible else ACCENT,
            )

    def _flip(self, index: int):
        result = self.game.choose(index)
        self._render_memory()
        self._persist_session()
        if result == "miss":
            self._pending_hide = self.after(700, self._hide_mismatch)
        elif result == "lost":
            messagebox.showinfo("Испытание завершено",
                "Время вышло. Начни новую игру." if self.time_trial_mode else
                "Лимит ходов исчерпан. Начни новую игру." if self.move_limit_mode
                else "Первая ошибка завершила режим «Без ошибок». Начни новую игру.")
        elif result == "win":
            # Assisted wins count as completed games, but do not distort
            # the unassisted personal record.
            if self.game.hints_used == 0 and not self.practice_replay and not self.move_limit_mode and not self.time_trial_mode:
                if self.perfect_mode:
                    self.perfect_stats = record_memory_win(self.perfect_stats, self.game.moves, self.pair_count)
                elif self.daily_mode:
                    self.daily_stats = record_daily_challenge_win(
                        self.daily_stats, self.game.moves, self.daily_day, self.pair_count)
                else:
                    self.memory_stats = record_memory_win(self.memory_stats, self.game.moves, self.pair_count)
                    self.best_normal_score = updated_best_score(self.best_normal_score, self.game.score, True)
            try:
                if self.practice_replay or self.move_limit_mode or self.time_trial_mode:
                    pass
                elif self.perfect_mode:
                    save_memory_stats(self.perfect_path, self.perfect_stats)
                elif self.daily_mode:
                    save_memory_stats(self.daily_path, self.daily_stats)
                else:
                    save_memory_stats(self.stats_path, self.memory_stats)
                    save_best_score(self.score_path, self.best_normal_score)
            except OSError:
                # An unavailable user profile must not prevent finishing a game.
                pass
            self._render_memory()
            best = (self.perfect_stats["best_moves"] if self.perfect_mode else
                    self.daily_stats["best_moves"] if self.daily_mode else self.memory_stats["best_moves"])
            suffix = ('Испытание на время — рекорды не изменяются.' if self.time_trial_mode else
                      'Режим с лимитом — рекорды не изменяются.' if self.move_limit_mode else
                      "Повтор раскладки — рекорды не изменяются." if self.practice_replay else
                      "С подсказками — рекорд не изменён." if self.game.hints_used else
                      f"Рекорд: {best} ходов.")
            stars = "★" * self.game.completion_stars()
            messagebox.showinfo("Победа", f"Все пары найдены за {self.game.moves} ходов!\nОценка: {stars}\nТочность: {self.game.completion_accuracy()}%\nОчки: {self.game.score}\n{suffix}")

    def _memory_hint(self):
        if self.current_page != "memory" or self.perfect_mode or self.move_limit_mode or self.time_trial_mode or self._pending_hide is not None:
            return
        if self.game.peek_pair() is None:
            return
        self._persist_session()
        self._render_memory()
        self._pending_hint = self.after(1800, self._hide_hint)

    def _hide_hint(self):
        self._pending_hint = None
        self.game.hide_hint()
        self._render_memory()

    def _hide_mismatch(self):
        self._pending_hide = None
        self.game.hide_mismatch()
        self._render_memory()

    def _handle_memory_key(self, event):
        action = gallery_shortcut_action(event.keysym, event.state)
        if action == "toggle_fullscreen":
            # A reversible desktop-only display preference; no image files change.
            self.attributes("-fullscreen", not bool(self.attributes("-fullscreen")))
            return "break"
        if action == "focus":
            if self.current_page != "gallery":
                self._show("gallery")
            self.gallery_filter_entry.focus_set()
            self.gallery_filter_entry.select_range(0, tk.END)
            return "break"
        if action == "clear" and bool(self.attributes("-fullscreen")):
            # Escape should always offer a way out of immersive mode.
            self.attributes("-fullscreen", False)
            return "break"
        if self.current_page == "gallery" and action == "clear":
            self._clear_gallery_filter()
            return "break"
        if self.current_page == "gallery" and action == "choose_folder":
            self._choose_folder()
            return "break"
        if self.current_page == "gallery" and action == "copy_filename":
            self._copy_gallery_filename()
            return "break"
        if self.current_page == "gallery" and action == "copy_relative_path":
            self._copy_gallery_relative_path()
            return "break"
        if self.current_page == "gallery" and action == "copy_path":
            self._copy_gallery_path()
            return "break"
        if self.current_page == "gallery" and action == "refresh":
            self._reload_folder()
            return "break"
        if self.current_page == "gallery" and action == "toggle_slideshow":
            self._toggle_slideshow()
            return "break"
        if self.current_page == "gallery" and action == "cycle_speed":
            self._cycle_slideshow_speed()
            return "break"
        if self.current_page == "gallery" and action == "random_image":
            self._random_image()
            return "break"
        if self.current_page == "gallery" and action == "previous_image":
            return self._step_gallery(-1)
        if self.current_page == "gallery" and action == "next_image":
            return self._step_gallery(1)
        if self.current_page == "gallery" and action in ("previous_page", "next_page"):
            # Preserve ordinary PageUp/PageDown editing in the search field.
            if getattr(event, "widget", None) is getattr(self, "gallery_filter_entry", object()):
                return
            return self._step_gallery(-10 if action == "previous_page" else 10)
        if self.current_page == "gallery" and action in ("first_image", "last_image"):
            # Do not steal Home/End when editing the search field.
            if getattr(event, "widget", None) is getattr(self, "gallery_filter_entry", object()):
                return
            return self._jump_gallery(action == "first_image")
        if self.current_page != "memory":
            return
        # Arrow navigation is available when a memory card has keyboard
        # focus. Other buttons retain their normal keyboard shortcuts.
        focused = getattr(event, "widget", None)
        if focused in self.buttons:
            current = self.buttons.index(focused)
            if event.keysym in ("Left", "Right", "Up", "Down"):
                columns = 2 if self.pair_count == 2 else 4
                next_index = memory_grid_next_index(
                    current, event.keysym, len(self.buttons), columns)
                self.buttons[next_index].focus_set()
                return "break"
            if event.keysym in ("Return", "KP_Enter"):
                self._flip(current)
                return "break"
        if event.keysym.lower() == "h":
            self._memory_hint()
            return
        if is_new_game_key(event.keysym):
            self._new_game()
            return
        index = memory_key_to_index(event.keysym)
        if index is not None:
            self._flip(index)

    def _cycle_pairs(self):
        sizes = (2, 4, 6, 8)
        self.shared_challenge_day = None
        self._set_pair_count(sizes[(sizes.index(self.pair_count) + 1) % len(sizes)])

    def _set_pair_count(self, pairs: int, *, start_new_game: bool = True):
        # Keep records for each difficulty separate, including daily rewards.
        self.pair_count = pairs
        suffix = "" if self.pair_count == 8 else f"_{self.pair_count}_pairs"
        self.stats_path = self.base_stats_path.with_name(f"memory_stats{suffix}.json")
        self.memory_stats = load_memory_stats(self.stats_path, self.pair_count)
        self.score_path = self.stats_path.with_name(f'normal_best_score{suffix}.json')
        self.best_normal_score = load_best_score(self.score_path)
        self.perfect_path = self.stats_path.with_name(f"perfect_challenge{suffix}.json")
        self.perfect_stats = load_memory_stats(self.perfect_path, self.pair_count)
        self.daily_path = self.stats_path.with_name(f"daily_challenge{suffix}.json")
        self.daily_stats = load_daily_challenge(self.daily_path, date.today().isoformat(), self.pair_count)
        if start_new_game:
            self._new_game()

    def _tick_time_trial(self):
        if self.time_trial_mode:
            self.game.expire_if_needed()
            if self.current_page == "memory":
                self._render_memory()
        self.after(250, self._tick_time_trial)

    def _toggle_time_trial_mode(self):
        self.shared_challenge_day = None
        self.time_trial_mode = not self.time_trial_mode
        if self.time_trial_mode:
            self.daily_mode = False
            self.perfect_mode = False
            self.move_limit_mode = False
        self._new_game()

    def _start_daily_today(self):
        """One-click daily board, not an imported practice code."""
        self.shared_challenge_day = None
        self.daily_mode = True
        self.time_trial_mode = False
        self.perfect_mode = False
        self.move_limit_mode = False
        self._new_game()

    def _toggle_daily_mode(self):
        self.shared_challenge_day = None
        self.daily_mode = not self.daily_mode
        if self.daily_mode:
            self.time_trial_mode = False
            self.move_limit_mode = False
        if self.daily_mode:
            self.perfect_mode = False
        self._new_game()

    def _toggle_perfect_mode(self):
        self.shared_challenge_day = None
        self.perfect_mode = not self.perfect_mode
        if self.perfect_mode:
            self.time_trial_mode = False
            self.move_limit_mode = False
        if self.perfect_mode:
            self.daily_mode = False
        self._new_game()

    def _toggle_move_limit_mode(self):
        self.shared_challenge_day = None
        self.move_limit_mode = not self.move_limit_mode
        if self.move_limit_mode:
            self.time_trial_mode = False
            self.perfect_mode = False
            self.daily_mode = False
        self._new_game()

    def _replay_memory_board(self):
        """Replay exactly the current layout for practice, including restored boards."""
        layout = list(self.game.cards)
        self._new_game(reuse_seed=True)
        self.game.cards = layout
        self._render_memory()

    def _new_game(self, reuse_seed: bool = False):
        # Pure game-controller tests use a minimal window without storage.
        # Only the actual desktop application owns a checkpoint path.
        if getattr(self, "session_path", None) is not None:
            clear_session(self.session_path)
        # Cancel the old game's pending mismatch before replacing its state.
        if self._pending_hide is not None:
            self.after_cancel(self._pending_hide)
            self._pending_hide = None
        if self._pending_hint is not None:
            self.after_cancel(self._pending_hint)
            self._pending_hint = None
        self.practice_replay = reuse_seed or getattr(self, 'shared_challenge_day', None) is not None
        if self.daily_mode:
            self.daily_day = getattr(self, 'shared_challenge_day', None) or date.today().isoformat()
            self.daily_stats = load_daily_challenge(self.daily_path, self.daily_day, self.pair_count)
            if not reuse_seed:
                self.last_memory_seed = daily_challenge_seed(self.daily_day, self.pair_count)
            self.game = MemoryGame(seed=self.last_memory_seed, pair_count=self.pair_count)
            # Same pair positions as Android, regardless of Python/Kotlin RNG.
            # Local symbol/image libraries remain platform-specific.
            self.game.cards = [
                SYMBOLS[i] for i in daily_positions(self.daily_day, self.pair_count)
            ]
        else:
            if not reuse_seed:
                self.last_memory_seed = random.SystemRandom().randrange(1 << 63)
            self.game = MemoryGame(seed=self.last_memory_seed,
                                   perfect_mode=self.perfect_mode, pair_count=self.pair_count,
                                   move_limit=self.pair_count * 2 if getattr(self, 'move_limit_mode', False) else None,
                                    time_limit_seconds=90 if getattr(self, 'time_trial_mode', False) else None)
        self._show("memory")

    def _gallery_page(self):
        toolbar = tk.Frame(self.content, bg=BACKGROUND)
        toolbar.pack(fill="x", pady=8)
        browse = tk.Frame(toolbar, bg=BACKGROUND)
        browse.pack(fill="x")
        navigation = tk.Frame(toolbar, bg=BACKGROUND)
        navigation.pack(fill="x", pady=(5, 0))

        self._button(browse, "Выбрать папку", self._choose_folder).pack(side="left", padx=4)
        self._button(browse, "Обновить список", self._reload_folder).pack(side="left", padx=4)
        self._button(browse, "Случайное без повторов", self._random_image).pack(side="left", padx=4)
        self.favorite_button = self._button(browse, "☆ В избранное", self._toggle_favorite)
        self.favorite_button.pack(side="left", padx=3)
        self.favorites_filter_button = self._button(browse, "☆ Все", self._toggle_favorites_filter)
        self.favorites_filter_button.pack(side="left", padx=3)

        self.slideshow_button = self._button(navigation, "▶ Слайд-шоу", self._toggle_slideshow)
        self.slideshow_button.pack(side="left", padx=4)
        self.slideshow_speed_button = self._button(navigation, f"{self.slideshow_delay_ms // 1000}с",
                                                   self._cycle_slideshow_speed)
        self.slideshow_speed_button.pack(side="left", padx=2)
        self._button(navigation, "◀", lambda: self._step_gallery(-1)).pack(side="left", padx=2)
        self._button(navigation, "▶", lambda: self._step_gallery(1)).pack(side="left", padx=2)
        self._button(navigation, "Очистить", self._clear_gallery_filter).pack(side="right", padx=4)
        filter_box = tk.Entry(navigation, textvariable=self.gallery_filter, width=12,
                              bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat")
        filter_box.pack(side="left", fill="x", expand=True, padx=6, ipady=8)
        self.gallery_filter_entry = filter_box
        status_row = tk.Frame(self.content, bg=BACKGROUND)
        status_row.pack(fill="x", pady=(0, 6))
        self.gallery_status = self._label(status_row, "Выбери папку с изображениями", 12)
        self.gallery_status.pack(side="left", padx=(4, 10))
        self.gallery_scan_status = self._label(status_row, "", 10)
        self.gallery_scan_status.pack(side="left", padx=(0, 8))
        self.gallery_cancel_button = self._button(status_row, "Отменить поиск", self._cancel_gallery_scan)
        self.gallery_cancel_button.pack(side="left")
        self._update_gallery_scan_status()
        panel = tk.Frame(self.content, bg=BACKGROUND)
        panel.pack(fill="both", expand=True)
        self.gallery_list = tk.Listbox(
            panel, bg=PANEL, fg=TEXT, selectbackground="#2758a4",
            relief="flat", width=32, font=("Segoe UI", 11),
        )
        self.gallery_list.pack(side="left", fill="y", padx=(0, 10))
        self.gallery_list.bind("<<ListboxSelect>>", self._selected_image)
        self.gallery_list.bind("<Left>", lambda _event: self._step_gallery(-1))
        self.gallery_list.bind("<Right>", lambda _event: self._step_gallery(1))
        self.gallery_preview = tk.Label(
            panel, bg=PANEL, fg=TEXT, text="Изображения остаются на компьютере",
            font=("Segoe UI", 13),
        )
        self.gallery_preview.pack(side="left", fill="both", expand=True)
        gallery_help = tk.Label(self.content, text="Ctrl+F — поиск  •  Esc — очистить  •  F3 — относительный путь  •  F4 — полный путь  •  F5 — обновить  •  F6 — слайд-шоу  •  F7 — скорость  •  F8 — случайное  •  F11 — полный экран  •  ◀/▶ — листать  •  Фильтры: ext:png,jpg  •  folder:Эрза,Риас  •  folder:\"Моя папка\"  •  name:001  •  -черновик  •  -ext:gif",
                 bg=BACKGROUND, fg=ACCENT, font=("Segoe UI", 10), justify="left")
        gallery_help.pack(fill="x", pady=(0, 6))
        gallery_help.bind("<Configure>", lambda event: gallery_help.config(
            wraplength=max(1, event.width - 6)))
        self._refresh_gallery()

    def _gallery_filter_changed(self, *_):
        if self.current_page == "gallery":
            self._refresh_gallery()

    def _clear_gallery_filter(self):
        self.gallery_filter.set("")

    def _choose_folder(self):
        # Reopen the picker in the current library rather than at the disk root.
        options = {"title": "Папка с изображениями"}
        if self.gallery_root is not None and self.gallery_root.is_dir():
            options["initialdir"] = str(self.gallery_root)
        folder = filedialog.askdirectory(**options)
        if not folder:
            return
        self._request_gallery_scan(Path(folder))

    def _reload_folder(self):
        """Refresh the selected library without blocking the window."""
        if self._gallery_scan_pending is not None:
            root = self._gallery_scan_pending[1]
        elif (self._gallery_scan_active is not None and
              self._gallery_scan_active[0] == self._gallery_scan_serial):
            root = self._gallery_scan_active[1]
        else:
            root = self._gallery_requested_root or self.gallery_root
        if root is None:
            self.gallery_status.config(text="Сначала выбери папку с изображениями")
            return
        self._request_gallery_scan(root)

    def _update_gallery_scan_status(self):
        if self.current_page != "gallery":
            return
        self.gallery_scan_status.config(text=self._gallery_scan_note)
        waiting = self._gallery_scan_pending is not None or (
            self._gallery_scan_active is not None and
            self._gallery_scan_active[0] == self._gallery_scan_serial)
        self.gallery_cancel_button.config(state=tk.NORMAL if waiting else tk.DISABLED)

    def _request_gallery_scan(self, root):
        self._gallery_requested_root = root
        self._gallery_scan_serial += 1
        self._gallery_scan_pending = (self._gallery_scan_serial, root)
        self._gallery_scan_note = "Ищу изображения в фоне…"
        if self._gallery_scan_active is not None:
            self._gallery_scan_active[2].set()
        else:
            self._launch_gallery_scan()
        self._update_gallery_scan_status()

    def _launch_gallery_scan(self):
        token, root = self._gallery_scan_pending
        self._gallery_scan_pending = None
        cancellation = threading.Event()
        self._gallery_scan_active = (token, root, cancellation)
        results = self._gallery_scan_results

        def enumerate_local():
            try:
                incomplete = False

                def track_unreadable_directory():
                    nonlocal incomplete
                    incomplete = True

                images = collect_gallery_images(root, cancelled=cancellation.is_set,
                                                require_root=True, on_unreadable_directory=track_unreadable_directory)
                keys = {}
                for path in images:
                    if cancellation.is_set():
                        break
                    try:
                        keys[path] = favorite_key(path)
                    except (OSError, RuntimeError):
                        keys[path] = str(path)
                results.put((token, root, images, keys, None, incomplete))
            except Exception as error:
                results.put((token, root, None, None, error, False))

        try:
            threading.Thread(target=enumerate_local, daemon=True, name="NovaGalleryScan").start()
        except RuntimeError as error:
            # Follow the same completion path as an unreadable folder.
            results.put((token, root, None, None, error, False))
        self._gallery_scan_job = self.after(35, self._poll_gallery_scan)

    def _poll_gallery_scan(self):
        self._gallery_scan_job = None
        try:
            token, root, files, keys, error, incomplete = self._gallery_scan_results.get_nowait()
        except Empty:
            self._gallery_scan_job = self.after(35, self._poll_gallery_scan)
            return
        self._gallery_scan_active = None
        if token == self._gallery_scan_serial:
            if error is None and incomplete and self.gallery_files:
                self._gallery_scan_note = (
                    "Не все вложенные папки удалось прочитать. Прежняя галерея сохранена.")
            elif error is None:
                self.gallery_root = root
                self.gallery_files = files
                self._gallery_keys = keys
                self._gallery_scan_note = "Не все вложенные папки удалось прочитать." if incomplete else ""
                if self.current_page == "gallery":
                    self._refresh_gallery()
                    # A file can be replaced without changing its path.
                    # Refresh only the visible preview after a successful scan.
                    if self._previewed_path is not None:
                        self._open_image(self._previewed_path)
            else:
                self._gallery_scan_note = "Не удалось прочитать новую папку." if self.gallery_root is None else (
                    "Не удалось прочитать папку. Прежняя галерея сохранена.")
        if self._gallery_scan_pending is not None:
            self._launch_gallery_scan()
        self._update_gallery_scan_status()

    def _cancel_gallery_scan(self):
        self._gallery_requested_root = None
        self._gallery_scan_serial += 1
        self._gallery_scan_pending = None
        if self._gallery_scan_active is not None:
            self._gallery_scan_active[2].set()
        self._gallery_scan_note = "Поиск отменён."
        self._update_gallery_scan_status()

    def _stop_gallery_scan_on_destroy(self, event):
        if event.widget is self:
            self._gallery_scan_pending = None
            if self._gallery_scan_active is not None:
                self._gallery_scan_active[2].set()
            if self._gallery_scan_job is not None:
                self.after_cancel(self._gallery_scan_job)
                self._gallery_scan_job = None

    def _toggle_favorites_filter(self):
        self.favorites_only = not self.favorites_only
        self.favorites_filter_button.config(text="★ Избранные" if self.favorites_only else "☆ Все")
        self._refresh_gallery()

    def _toggle_favorite(self):
        selection = self.gallery_list.curselection()
        if selection and selection[0] < len(self.visible_gallery_indices):
            path = self.gallery_files[self.visible_gallery_indices[selection[0]]]
        else:
            path = self._previewed_path
        if path is None or path not in self.gallery_files:
            self.gallery_status.config(text="Выбери изображение для избранного")
            return
        key = favorite_key(path)
        updated = set(self.favorites)
        if key in updated:
            updated.remove(key)
        else:
            updated.add(key)
        try:
            save_favorites(self.favorites_path, updated)
        except OSError as exc:
            messagebox.showerror("Избранное", f"Не удалось сохранить: {exc}")
            return
        self.favorites = updated
        self._refresh_gallery()

    def _refresh_gallery(self):
        if not hasattr(self, "gallery_list"):
            return
        self.gallery_list.delete(0, tk.END)
        # A different filter/folder starts a fresh random shuffle.
        self._seen_random_indices.clear()
        self._slideshow_found_in_cycle = False
        query = self.gallery_filter.get()
        keys = getattr(self, "_gallery_keys", {})
        def favorite(path):
            key = keys.get(path)
            return (favorite_key(path) if key is None else key) in self.favorites
        favorites = [favorite(path) for path in self.gallery_files]
        self.visible_gallery_indices = [
            index for index, path in enumerate(self.gallery_files)
            if (not query or gallery_matches_query(path, query, self.gallery_root))
            and (not self.favorites_only or favorites[index])
        ]
        if not self.visible_gallery_indices and self.slideshow_enabled:
            self._stop_slideshow()
        # A removed or newly excluded image must not remain in the preview.
        visible_paths = [self.gallery_files[i] for i in self.visible_gallery_indices]
        if self._previewed_path is not None and not gallery_preview_is_visible(
                self._previewed_path, visible_paths):
            self._previewed_path = None
            self.gallery_photo = None
            self.gallery_preview.config(image="", text="Выбери изображение из списка")
        rows = []
        for index in self.visible_gallery_indices:
            path = self.gallery_files[index]
            name = str(path.relative_to(self.gallery_root)) if self.gallery_root else path.name
            rows.append(("★ " if favorites[index] else "  ") + name)
        if rows:
            self.gallery_list.insert(tk.END, *rows)
        # Keep Next/Previous anchored to the same image after a rescan.
        selected = gallery_preview_index(self._previewed_path, visible_paths)
        if selected is not None:
            self.gallery_list.selection_set(selected)
            self.gallery_list.see(selected)
        self.gallery_status.config(
            text=f"Показано: {len(self.visible_gallery_indices)} / {len(self.gallery_files)} · ★ {sum(favorites)}"
        )

    def _copy_gallery_filename(self):
        """Copy only the filename, without exposing the private folder path."""
        selection = self.gallery_list.curselection()
        if not selection or selection[0] >= len(self.visible_gallery_indices):
            self.gallery_status.config(text="Сначала выбери изображение в списке")
            return
        path = self.gallery_files[self.visible_gallery_indices[selection[0]]]
        self.clipboard_clear()
        self.clipboard_append(path.name)
        self.gallery_status.config(text="Имя изображения скопировано (F2)")

    def _copy_gallery_relative_path(self):
        """Copy a shareable relative path without leaking the library root."""
        selection = self.gallery_list.curselection()
        if not selection or selection[0] >= len(self.visible_gallery_indices):
            self.gallery_status.config(text="Сначала выбери изображение в списке")
            return
        if self.gallery_root is None:
            self.gallery_status.config(text="Сначала выбери папку галереи")
            return
        path = self.gallery_files[self.visible_gallery_indices[selection[0]]]
        try:
            relative = path.relative_to(self.gallery_root)
        except ValueError:
            self.gallery_status.config(text="Изображение вне выбранной папки")
            return
        self.clipboard_clear()
        self.clipboard_append(relative.as_posix())
        self.gallery_status.config(text="Относительный путь скопирован (F3)")

    def _copy_gallery_path(self):
        """Copy the selected local file path on request, without opening it."""
        selection = self.gallery_list.curselection()
        if not selection or selection[0] >= len(self.visible_gallery_indices):
            self.gallery_status.config(text="Сначала выбери изображение в списке")
            return
        path = self.gallery_files[self.visible_gallery_indices[selection[0]]]
        self.clipboard_clear()
        self.clipboard_append(str(path.absolute()))
        self.gallery_status.config(text="Путь к изображению скопирован")

    def _selected_image(self, _event=None):
        selection = self.gallery_list.curselection()
        if selection:
            self._open_image(self.gallery_files[self.visible_gallery_indices[selection[0]]])

    def _step_gallery(self, direction: int):
        """Move through the filtered list without touching the source files."""
        selection = self.gallery_list.curselection()
        current = selection[0] if selection else None
        target = gallery_step_index(current, len(self.visible_gallery_indices), direction)
        if target is None:
            return "break"
        self.gallery_list.selection_clear(0, tk.END)
        self.gallery_list.selection_set(target)
        self.gallery_list.see(target)
        self._selected_image()
        return "break"

    def _jump_gallery(self, first: bool):
        """Jump to either edge of the current filtered list."""
        count = len(self.visible_gallery_indices)
        if not count:
            return "break"
        target = 0 if first else count - 1
        self.gallery_list.selection_clear(0, tk.END)
        self.gallery_list.selection_set(target)
        self.gallery_list.see(target)
        self._selected_image()
        return "break"

    def _stop_slideshow(self):
        if self._slideshow_job is not None:
            self.after_cancel(self._slideshow_job)
            self._slideshow_job = None
        self.slideshow_enabled = False
        button = getattr(self, "slideshow_button", None)
        if button is not None and button.winfo_exists():
            button.config(text="▶ Слайд-шоу")

    def _toggle_slideshow(self):
        if self.slideshow_enabled:
            self._stop_slideshow()
            return
        if not self.visible_gallery_indices:
            self.gallery_status.config(text="Нет изображений для слайд-шоу")
            return
        self.slideshow_enabled = True
        self._seen_random_indices.clear()
        self._slideshow_found_in_cycle = False
        self.slideshow_button.config(text="■ Стоп")
        self._slideshow_tick()

    def _cycle_slideshow_speed(self):
        self.slideshow_delay_ms = next_slideshow_delay_ms(self.slideshow_delay_ms)
        self.slideshow_speed_button.config(text=f"{self.slideshow_delay_ms // 1000}с")
        # Apply changes immediately without accumulating multiple timers.
        if self.slideshow_enabled and self._slideshow_job is not None:
            self.after_cancel(self._slideshow_job)
            self._slideshow_job = self.after(self.slideshow_delay_ms, self._slideshow_tick)

    def _slideshow_tick(self):
        self._slideshow_job = None
        if (not self.slideshow_enabled or self.current_page != "gallery"
                or not self.visible_gallery_indices):
            self._stop_slideshow()
            return
        # Do not decode new photos while the preview window is minimized.
        # Keep the slideshow enabled so it resumes on the next tick.
        if self.state() == "iconic":
            self._slideshow_job = self.after(getattr(self, "slideshow_delay_ms", 5000), self._slideshow_tick)
            return
        # Reuse the no-repeat selector and its file safety checks.
        count = len(self.visible_gallery_indices)
        if len(self._seen_random_indices) >= count:
            self._seen_random_indices.clear()
            self._slideshow_found_in_cycle = False
        if self._random_image():
            self._slideshow_found_in_cycle = True
        elif len(self._seen_random_indices) >= count and not self._slideshow_found_in_cycle:
            self._stop_slideshow()
            return
        self._slideshow_job = self.after(getattr(self, "slideshow_delay_ms", 5000), self._slideshow_tick)

    def _random_image(self) -> bool:
        if not self.gallery_files:
            messagebox.showinfo("Галерея", "Сначала выбери папку с изображениями.")
            return False
        if not self.visible_gallery_indices:
            self.gallery_status.config(text="Нет изображений по запросу")
            return False
        for visible_index in unseen_candidate_indices(
                len(self.visible_gallery_indices), self._seen_random_indices):
            self._seen_random_indices.add(visible_index)
            index = self.visible_gallery_indices[visible_index]
            if self._open_image(self.gallery_files[index]):
                self.gallery_list.selection_clear(0, tk.END)
                self.gallery_list.selection_set(visible_index)
                self.gallery_list.see(visible_index)
                self.gallery_status.config(
                    text=f"Без повторов: {len(self._seen_random_indices)} / {len(self.visible_gallery_indices)}"
                )
                return True
        self.gallery_list.selection_clear(0, tk.END)
        self.gallery_status.config(text="Не удалось открыть проверенные изображения — попробуй ещё раз")
        return False

    def _open_image(self, path: Path):
        try:
            if not is_safe_gallery_preview(path):
                raise ValueError("Файл слишком большой, отсутствует или стал ссылкой")
            with Image.open(path) as source:
                preview = load_gallery_preview(source)
            self.gallery_photo = ImageTk.PhotoImage(preview)
            self._previewed_path = path
            self.gallery_preview.config(image=self.gallery_photo, text="")
            return True
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            self.gallery_photo = None
            self._previewed_path = None
            self.gallery_preview.config(image="", text=f"Не удалось открыть {path.name}: {exc}")
            return False


if __name__ == "__main__":
    NovaDesktop().mainloop()
