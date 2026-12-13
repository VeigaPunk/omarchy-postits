"""One-line JSON for a waybar custom module. Local count only."""

from __future__ import annotations

import json
import os
import signal
import subprocess

from eurekabutwwkd.notes import format_stamp, list_notes, parse_created, summary


def payload() -> dict:
    notes = list_notes()
    count = len(notes)
    text = str(count)
    if count == 0:
        tip = "Local notes\nClick to paste a note"
        kind = "empty"
    else:
        latest = notes[0]
        tip = (
            f"{count} local notes\n"
            f"{format_stamp(parse_created(latest))}  {summary(latest.get('body', ''), 60)}\n"
            "Click to paste · right-click for the list"
        )
        kind = "notes"
    return {"text": text, "tooltip": tip, "class": kind}


def render() -> str:
    return json.dumps(payload(), ensure_ascii=False)


def ping_waybar() -> None:
    """Refresh the chip now: SIGRTMIN+14 to this user's waybar processes.

    Exact process name only. A bare pattern also matches swaybar and any waybar-* helper,
    and SIGRTMIN+N terminates a process that does not handle it.
    """
    if os.environ.get("EUREKABUTWWKD_NO_SIGNAL"):
        return
    try:
        number = int(signal.SIGRTMIN) + 14
        subprocess.run(
            ["pkill", f"-{number}", "-x", "-U", str(os.getuid()), "waybar"],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, ValueError):
        pass
