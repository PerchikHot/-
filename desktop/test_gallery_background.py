"""Nova gallery requests: nonblocking Tk, latest wins, local-only."""
import os
import threading
import time
import tkinter as tk
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

import nova_desktop as nova


class GalleryBackgroundTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        with patch.object(nova, "default_stats_path", return_value=self.base / "stats.json"), \
             patch.object(nova, "favorites_file", return_value=self.base / "favorites.json"):
            try:
                self.app = nova.NovaDesktop()
            except tk.TclError:
                if os.name == "nt":
                    raise
                self.skipTest("Tk requires a display")
        self.app.withdraw()
        self.addCleanup(self.app.destroy)
        self.app._show("gallery")

    def wait_until(self, predicate):
        limit = time.monotonic() + 10
        while time.monotonic() < limit:
            self.app.update()
            if predicate():
                return
            time.sleep(.008)
        self.fail("Timed out waiting for gallery")

    def folder(self, name):
        path = self.base / name
        path.mkdir()
        return path

    def test_large_local_library_renders_and_refresh_keeps_selection(self):
        root = self.folder("Изображения")
        sub = root / "Моя папка"
        sub.mkdir()
        for i in range(1200):
            (sub / f"{i}.png").touch()
        selected = sub / "1200.png"
        Image.new("RGB", (2, 2), "#132d4f").save(selected)
        content = selected.read_bytes()
        with patch.object(nova.filedialog, "askdirectory", return_value=str(root)):
            self.app._choose_folder()
        self.assertIsNone(self.app.gallery_root)
        self.wait_until(lambda: self.app.gallery_root == root)
        self.assertEqual(len(self.app.gallery_files), 1201)
        self.assertEqual(self.app.gallery_list.size(), 1201)
        self.app.gallery_filter.set('folder:"Моя папка" name:1200')
        self.app._refresh_gallery()
        self.assertEqual(self.app.gallery_list.size(), 1)
        self.app.gallery_list.selection_set(0)
        self.app._selected_image()
        self.assertEqual(self.app._previewed_path, selected)
        self.app._reload_folder()
        self.wait_until(lambda: self.app._gallery_scan_active is None)
        self.assertEqual(self.app.gallery_list.curselection(), (0,))
        self.assertEqual(self.app._previewed_path, selected)
        self.assertEqual(selected.read_bytes(), content)

    def test_worker_unblocks_tk_and_latest_selection_wins(self):
        old = self.folder("old")
        a = self.folder("a")
        b = self.folder("b")
        for root in (old, a, b):
            (root / f"{root.name}.png").touch()
        self.app._request_gallery_scan(old)
        self.wait_until(lambda: self.app.gallery_root == old)
        original = nova.collect_gallery_images
        started = threading.Event()
        release = threading.Event()
        events = []
        self.addCleanup(release.set)

        def slow(root, **kwargs):
            events.append((root, threading.get_ident(), kwargs["cancelled"]))
            if root == a:
                started.set()
                if not release.wait(7):
                    raise RuntimeError("Test worker was not released")
            # Emulate a Windows directory read finishing after cancellation.
            return original(root, require_root=True)

        with patch.object(nova, "collect_gallery_images", side_effect=slow):
            self.app._request_gallery_scan(a)
            self.wait_until(started.is_set)
            heartbeats = []
            self.app.after(0, lambda: heartbeats.append(True))
            self.wait_until(lambda: bool(heartbeats))
            self.app._show("match3")
            self.app._show("gallery")
            self.assertEqual(self.app.gallery_root, old)
            self.assertEqual(self.app.gallery_list.size(), 1)
            self.app._request_gallery_scan(b)
            self.assertTrue(events[0][2]())
            self.assertEqual(len(events), 1)
            release.set()
            self.wait_until(lambda: self.app.gallery_root == b)
            self.assertEqual([root for root, _, _ in events], [a, b])
            self.assertTrue(all(tid != threading.get_ident() for _, tid, _ in events))
            self.assertEqual(self.app.gallery_files, [b / "b.png"])

    def test_cancel_and_unavailable_refresh_do_not_replace_gallery(self):
        root = self.folder("current")
        (root / "only.png").touch()
        self.app._request_gallery_scan(root)
        self.wait_until(lambda: self.app.gallery_root == root)
        before = self.app.gallery_files[:]
        self.app._request_gallery_scan(self.base / "unavailable")
        self.wait_until(lambda: self.app._gallery_scan_active is None)
        self.assertIn("Прежняя галерея сохранена", self.app._gallery_scan_note)
        self.assertEqual(self.app.gallery_files, before)
        self.app._request_gallery_scan(self.folder("new"))
        self.app.gallery_cancel_button.invoke()
        self.wait_until(lambda: self.app._gallery_scan_active is None)
        self.assertEqual(self.app.gallery_root, root)
        self.assertEqual(self.app.gallery_files, before)
        self.assertEqual(self.app._gallery_scan_note, "Поиск отменён.")
