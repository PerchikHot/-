import test_gallery_background


class GalleryEditFilterTests(test_gallery_background.GalleryBackgroundTests):
    def test_gallery_filter_updates_on_edit_without_key_release(self):
        root = self.folder("gallery")
        for name in ("alpha.png", "beta.png"):
            (root / name).touch()
        self.app._request_gallery_scan(root)
        self.wait_until(lambda: self.app.gallery_root == root)
        self.assertEqual(self.app.gallery_list.size(), 2)
        self.app.gallery_filter_entry.insert(0, "beta")
        self.app.update()
        self.assertEqual(self.app.gallery_list.get(0, "end"), ("  beta.png",))
        self.app._show("match3")
        self.app.gallery_filter.set("alpha")
        self.app._show("gallery")
        self.assertEqual(self.app.gallery_list.get(0, "end"), ("  alpha.png",))
        self.app._clear_gallery_filter()
        self.assertEqual(self.app.gallery_list.size(), 2)
