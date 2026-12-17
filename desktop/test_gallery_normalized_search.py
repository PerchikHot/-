import tempfile
import unittest
from pathlib import Path
from nova_desktop import collect_gallery_images, gallery_matches_query


class NormalizedSearchTests(unittest.TestCase):
    def test_composed_queries_find_decomposed_folders_and_filenames(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / "Маи\u0306"
            folder.mkdir()
            (folder / "Cafe\u0301-001.png").touch()
            files = collect_gallery_images(root)
            self.assertEqual(len(files), 1)
            path = files[0]
            self.assertTrue(gallery_matches_query(path, 'folder:МАЙ CAFÉ', root))
            self.assertFalse(gallery_matches_query(path, '-path:май', root))
            self.assertFalse(gallery_matches_query(path, 'folder:маи', root))
            self.assertEqual(path.parent.name, "Маи\u0306")
