import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from nova_desktop import NovaDesktop


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


class GalleryRefreshPreviewTest(unittest.TestCase):
    def test_reload_shows_current_pixels_and_keeps_selection(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            photos = root / "photos"
            photos.mkdir()
            image = photos / "01.png"
            other = photos / "02.png"
            Image.new("RGB", (20, 20), (200, 30, 20)).save(image)
            Image.new("RGB", (20, 20), (120, 0, 0)).save(other)
            with patch("nova_desktop.default_stats_path", return_value=root / "stats.json"), patch(
                "nova_desktop.favorites_file", return_value=root / "favorites.json"
            ):
                try:
                    app = NovaDesktop()
                except tk.TclError as exc:
                    self.skipTest(f"Tk display unavailable: {exc}")
            try:
                def wait_for_scan():
                    deadline = time.monotonic() + 10
                    while app._gallery_scan_active is not None or app._gallery_scan_pending is not None:
                        if time.monotonic() >= deadline:
                            self.fail("Gallery scan did not finish")
                        app.update()
                        time.sleep(0.01)
                    app.update()

                def click(label):
                    button = next(
                        widget for widget in descendants(app.content)
                        if isinstance(widget, tk.Button) and widget.cget("text") == label
                    )
                    button.invoke()
                    app.update()

                def rgb():
                    value = app.tk.call(str(app.gallery_photo), "get", 0, 0)
                    return tuple(map(int, app.tk.splitlist(value)))

                app._show("gallery")
                with patch("nova_desktop.filedialog.askdirectory", return_value=str(photos)):
                    click("Выбрать папку")
                    wait_for_scan()
                app.gallery_list.selection_set(0)
                app.gallery_list.event_generate("<<ListboxSelect>>")
                app.update()
                self.assertEqual(rgb(), (200, 30, 20))
                self.assertEqual(app._previewed_path, image)

                Image.new("RGB", (20, 20), (30, 100, 220)).save(image)
                click("Обновить список")
                wait_for_scan()
                self.assertEqual(app._previewed_path, image)
                self.assertEqual(app.gallery_list.curselection(), (0,))
                self.assertEqual(rgb(), (30, 100, 220), "GALLERY_RELOAD_STALE_PREVIEW")
                self.assertEqual(app.gallery_list.size(), 2)

                image.unlink()
                click("Обновить список")
                wait_for_scan()
                self.assertIsNone(app.gallery_photo)
                self.assertIsNone(app._previewed_path)
                self.assertEqual(app.gallery_list.curselection(), ())
                self.assertEqual(app.gallery_list.size(), 1)
            finally:
                app.destroy()
