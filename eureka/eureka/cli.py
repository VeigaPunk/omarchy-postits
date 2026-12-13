"""Command line for the tray module and the note window."""

from __future__ import annotations

import os
import sys

HELP = """eureka — local post-it notes

  eureka capture    open a note and paste
  eureka list       list saved notes
  eureka waybar     print waybar JSON
  eureka add TEXT   save TEXT without opening a window
  eureka deliver NOTE_ID SESSION_ID
                    export that OMP session to eurekabutwwkd, then delete the note

Notes stay in $XDG_DATA_HOME/eureka/notes.json. New ideas go to headless OMP after reboot. Edits do not queue runs.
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
    if cmd == "reboot":
        from eureka.reboot import after_boot

        return after_boot()
    if cmd == "drain":
        from eureka.reboot import drain

        return drain()
    if cmd == "deliver" and len(args) == 3:
        from eureka.reboot import deliver

        print(deliver(args[1], args[2]))
        return 0
    if cmd == "waybar":
        from eureka.waybar import render

        print(render(), flush=True)
        return 0
    if cmd == "add":
        from eureka.notes import add_note
        from eureka.waybar import ping_waybar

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
        from eureka.ui import run

        return run(cmd)
    print(HELP, end="", file=sys.stderr)
    return 2
