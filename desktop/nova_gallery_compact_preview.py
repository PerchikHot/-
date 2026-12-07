"""Isolated packaging entry and real gallery viewport regression."""
import os
import sys
import tkinter as tk
from pathlib import Path
from PIL import Image
import nova_desktop


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


def smoke(app, profile):
    app.geometry("800x560+0+0")
    app._show("gallery")
    app.update()
    assert app.winfo_width() == 800
    entry = app.gallery_filter_entry
    buttons = {w.cget("text"): w for w in descendants(app.content) if isinstance(w, tk.Button)}
    clear = buttons["Очистить"]
    def fully_visible(widget):
        return bool(widget.winfo_ismapped()
                    and widget.winfo_width() >= widget.winfo_reqwidth()
                    and widget.winfo_rootx() >= app.winfo_rootx()
                    and widget.winfo_rootx() + widget.winfo_width() <= app.winfo_rootx() + app.winfo_width())
    assert fully_visible(entry) and fully_visible(clear), "NOVA_GALLERY_FILTER_OR_CLEAR_CLIPPED"
    for label in ("Выбрать папку", "Обновить список", "Случайное без повторов",
                  "☆ В избранное", "☆ Все", "▶ Слайд-шоу", "5с", "◀", "▶"):
        assert fully_visible(buttons[label]), label

    folder = profile / "fixtures"
    folder.mkdir(parents=True, exist_ok=True)
    red, blue = folder / "alpha-red.png", folder / "beta-blue.png"
    Image.new("RGB", (28, 20), "red").save(red)
    Image.new("RGB", (28, 20), "blue").save(blue)
    before = [p.read_bytes() for p in (red, blue)]
    app.gallery_root = folder
    app.gallery_files = [red, blue]
    app.gallery_filter.set("alpha")
    app._refresh_gallery()
    assert app.gallery_list.size() == 1
    buttons["▶"].invoke()
    assert app._previewed_path == red and app.gallery_photo is not None
    clear.invoke()
    assert app.gallery_filter.get() == "" and app.gallery_list.size() == 2
    assert app.gallery_list.curselection() == (0,) and app._previewed_path == red
    buttons["▶"].invoke()
    assert app._previewed_path == blue and app.gallery_photo is not None
    buttons["5с"].invoke()
    selected_speed = buttons["5с"].cget("text")
    assert selected_speed != "5с"
    app._show("memory")
    app._show("gallery")
    app.update()
    assert any(isinstance(w, tk.Button) and w.cget("text") == selected_speed
               for w in descendants(app.content))
    assert [p.read_bytes() for p in (red, blue)] == before
    (profile / "result.txt").write_text("NOVA_GALLERY_COMPACT_CONTROLS_AND_NAVIGATION_OK", encoding="utf8")


if __name__ == "__main__":
    is_smoke = "--smoke" in sys.argv
    profile = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "NovaGame-Windows-Gallery-Compact-Test"
    if is_smoke:
        profile = Path(os.environ["RUNNER_TEMP"]) / "nova-gallery-compact-smoke"
    nova_desktop.default_stats_path = lambda: profile / "memory_stats.json"
    nova_desktop.favorites_file = lambda: profile / "gallery_favorites.json"
    app = nova_desktop.NovaDesktop()
    if is_smoke:
        try:
            smoke(app, profile)
        finally:
            app.destroy()
    else:
        app.mainloop()
