"""Open the post-it, save a paste, and check the list labels."""

from __future__ import annotations

import os
import sys
import tempfile
from unittest.mock import patch
from pathlib import Path

os.environ.setdefault("EUREKA_NO_SIGNAL", "1")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from eureka.notes import list_notes
from eureka.ui import FONT, Board


def walk(widget):
    yield widget
    child = widget.get_first_child()
    while child is not None:
        yield from walk(child)
        child = child.get_next_sibling()


def main() -> int:
    tmp = tempfile.TemporaryDirectory()
    os.environ["EUREKA_NOTES_PATH"] = str(Path(tmp.name) / "notes.json")
    errors: list[str] = []

    def on_activate(app):
        window = Gtk.ApplicationWindow(application=app, title="eureka-smoke")
        window.set_default_size(420, 500)
        board = Board(window)
        window.set_child(board.stack)
        board.show_capture(force=True)
        board.buffer.set_text("buy oat milk\nthis second line stays off the summary")
        board.on_save()
        saved = list_notes()
        if len(saved) != 1:
            errors.append(f"expected 1 note, got {len(saved)}")
        board.buffer.set_text("buy oat milk\nthis second line stays off the summary")
        board.on_save()
        if len(list_notes()) != 1:
            errors.append("second save created another note")
        board.show_list()
        labels = [w.get_text() for w in walk(window) if isinstance(w, Gtk.Label)]
        joined = "\n".join(labels)
        if "buy oat milk" not in joined:
            errors.append(f"summary missing from {labels!r}")
        if "second line" in joined:
            errors.append("list showed more than the brief summary")
        import re

        stamp = next((item for item in labels if "[" in item), "")
        if re.fullmatch(r"\d{2}:\d{2} \[\d{2}:\d{2}\]", stamp) is None:
            errors.append(f"stamp {stamp!r} is not dd:mm [hh:mm]")
        if FONT not in board.face.get_property("font"):
            errors.append(f"font tag is {board.face.get_property('font')!r}")
        app.quit()

    app = Gtk.Application(application_id="org.omarchy.eureka.smoke")
    app.connect("activate", on_activate)
    with patch("eureka.reboot.schedule") as schedule:
        app.run([])
        schedule.assert_called_once_with(True)
    tmp.cleanup()
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("smoke ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
