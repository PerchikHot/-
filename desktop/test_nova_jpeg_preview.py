"""Synthetic previews: no real photo folder is needed."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from types import SimpleNamespace
import unittest

from PIL import Image, ImageDraw, JpegImagePlugin

from nova_desktop import NovaDesktop


class GalleryJpegPreviewTests(unittest.TestCase):
    def render(self, path):
        widget = SimpleNamespace(config=lambda **kwargs: None)
        fake = SimpleNamespace(gallery_preview=widget)
        with patch("nova_desktop.ImageTk.PhotoImage", side_effect=lambda image: image):
            self.assertTrue(NovaDesktop._open_image(fake, path))
        self.assertEqual(fake._previewed_path, path)
        return fake.gallery_photo

    def test_camera_jpeg_is_subsampled_before_full_decode(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "portrait-24mp.jpg"
            with Image.new("RGB", (6000, 4000), (10, 10, 10)) as source:
                draw = ImageDraw.Draw(source)
                draw.rectangle((0, 2000, 2999, 3999), fill=(10, 10, 240))
                draw.rectangle((0, 0, 2999, 1999), fill=(240, 10, 10))
                exif = source.getexif()
                exif[274] = 6
                source.save(path, "JPEG", exif=exif, quality=85)
            original = sha256(path.read_bytes()).hexdigest()
            load_sizes = []
            load = JpegImagePlugin.JpegImageFile.load
            def track(image, *args, **kwargs):
                if image.tile:
                    load_sizes.append(image.size)
                return load(image, *args, **kwargs)
            with patch.object(JpegImagePlugin.JpegImageFile, "load", track):
                jpg = self.render(path)
            self.assertEqual(jpg.size, (433, 650))
            x, y = jpg.getpixel((70, 100)), jpg.getpixel((365, 100))
            self.assertGreater(x[2], 200)
            self.assertGreater(y[0], 200)
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), original)
            self.assertEqual(load_sizes, [(1500, 1000)], "NOVA_JPEG_DECODED_FULL_ORIGINAL")

    def test_png_retains_its_alpha_and_preview_dimensions(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "transparent.png"
            with Image.new("RGBA", (1200, 800), (10, 20, 35, 123)) as source:
                source.save(path, "PNG")
            preview = self.render(path)
            self.assertEqual(preview.size, (900, 600))
            self.assertEqual(preview.getpixel((50, 50))[3], 123)


if __name__ == "__main__":
    unittest.main()
