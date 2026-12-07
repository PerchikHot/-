"""Isolated Windows packaging entry point and Canvas restart regression."""
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import tkinter as tk
import nova_desktop


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


def smoke(app, profile):
    app.update_idletasks()
    app._show("reaction")
    app.update()
    start = next(widget for widget in descendants(app.content)
                 if isinstance(widget, tk.Button)
                 and widget.cget("text") == "Начать новый раунд")
    canvas = app.reaction_canvas
    start.invoke()
    app.reaction_pause_button.invoke()
    assert app.reaction_paused and canvas.find_withtag("pause_overlay")
    start.invoke()
    stale_pause = bool(canvas.find_withtag("pause_overlay"))
    assert app.reaction_running and not app.reaction_paused

    # Complete a no-score round deterministically; this still calls the
    # original expiration and result-rendering routines.
    app._reaction_mode_changed()
    start.invoke()
    app.after_cancel(app.reaction_job)
    app.reaction_deadline = time.monotonic() - 1
    app._reaction_tick()
    assert not app.reaction_running and not canvas.find_withtag("target")
    old_results = set(canvas.find_all())
    assert old_results
    assert any("РАУНД ЗАВЕРШЁН" in canvas.itemcget(item, "text")
               for item in old_results)
    start.invoke()
    stale_result = bool(old_results.intersection(canvas.find_all()))
    assert (stale_pause, stale_result) == (False, False), (
        f"NOVA_REACTION_RESTART_STALE_OVERLAYS pause={stale_pause} result={stale_result}"
    )
    assert app.reaction_running and app.reaction_job is not None
    assert app.reaction_deadline - time.monotonic() > 25
    assert len(canvas.find_withtag("target")) == len(canvas.find_all()) == 2
    assert app.reaction_score == app.reaction_misses == app.reaction_points == 0
    x, y, _ = app.reaction_target
    app._reaction_click(SimpleNamespace(x=x, y=y))
    assert app.reaction_score == 1 and app.reaction_points == 100
    profile.mkdir(parents=True, exist_ok=True)
    (profile / "result.txt").write_text("NOVA_REACTION_CLEAN_RESTART_OK", encoding="utf8")


if __name__ == "__main__":
    is_smoke = "--smoke" in sys.argv
    profile = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "NovaGame-Windows-Reaction-Restart-Test"
    if is_smoke:
        profile = Path(os.environ["RUNNER_TEMP"]) / "nova-reaction-restart-smoke"
    nova_desktop.default_stats_path = lambda: profile / "memory_stats.json"
    nova_desktop.favorites_file = lambda: profile / "gallery_favorites.json"
    app = nova_desktop.NovaDesktop()
    if is_smoke:
        try:
            smoke(app, profile)
        finally:
            app._stop_reaction()
            app.destroy()
    else:
        app.mainloop()
