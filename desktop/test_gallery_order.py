import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nova_desktop import collect_gallery_images


class GalleryOrderTests(unittest.TestCase):
    def test_equal_natural_keys_are_stable_across_folder_listing_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            names = ["02.png", "2.png", "10.png"]
            for name in names:
                (root / name).touch()
            def scan(order):
                with patch("nova_desktop.os.walk", return_value=[(root, [], order)]):
                    return collect_gallery_images(root, max_images=2, require_root=True)
            self.assertEqual(scan(names), scan(list(reversed(names))))
            self.assertEqual([p.name for p in scan(names)], names[:2])
