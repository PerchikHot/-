import tempfile
import unittest
from pathlib import Path

from nova_desktop import collect_gallery_images


class GalleryUnicodeSortTests(unittest.TestCase):
    def test_superscript_folder_and_file_do_not_break_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "²"
            folder.mkdir()
            for name in ("²1.png", "10.png", "2.png"):
                (folder / name).touch()
            (root / "ordinary.png").touch()
            paths = collect_gallery_images(root, require_root=True)
            self.assertEqual(paths, [root / "ordinary.png", folder / "2.png",
                                     folder / "10.png", folder / "²1.png"])
