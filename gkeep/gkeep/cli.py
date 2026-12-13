"""Command line for the tray module and the note window."""

from __future__ import annotations

import os
import sys

HELP = """gkeep — local post-it notes

  gkeep capture    open a note and paste
  gkeep list       list saved notes
  gkeep waybar     print waybar JSON
  gkeep add TEXT   save TEXT without opening a window

Notes stay in $XDG_DATA_HOME/gkeep/notes.json. Nothing is sent anywhere.
"""


def detach() -> None:
    """Hand control back to the launcher now; the window lives on in its own session.

    Waybar's custom module blocks its refresh thread in waitpid() on every on-click child
    until that child exits, so a window left as its child freezes the chip while it is open.
    Drop the descriptors inherited from the launcher too (waybar leaks its signal pipe and
    its Hyprland event socket to on-click children).
    """
    if os.fork():
        os._exit(0)
    os.setsid()
    os.closerange(3, os.sysconf("SC_OPEN_MAX"))


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    cmd = args[0] if args else "capture"
    if cmd in ("-h", "--help", "help"):
        print(HELP, end="")
        return 0
    if cmd == "waybar":
        from gkeep.waybar import render

        print(render(), flush=True)
        return 0
    if cmd == "add":
        from gkeep.notes import add_note
        from gkeep.waybar import ping_waybar

        body = " ".join(args[1:]) if len(args) > 1 else sys.stdin.read()
        try:
            note = add_note(body)
        except ValueError:
            print("Write something first", file=sys.stderr)
            return 1
        ping_waybar()
        print(note["id"])
        return 0
    if cmd in ("capture", "list"):
        detach()
        from gkeep.ui import run

        return run(cmd)
    print(HELP, end="", file=sys.stderr)
    return 2
