"""Notes stored only under the local XDG data directory."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

SUMMARY_LIMIT = 72


def notes_path() -> Path:
    override = os.environ.get("EUREKA_NOTES_PATH")
    if override:
        path = Path(override).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
    root = os.environ.get("XDG_DATA_HOME")
    base = Path(root).expanduser() if root else Path.home() / ".local" / "share"
    directory = base / "eureka"
    directory.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(directory, 0o700)
    except OSError:
        pass
    return directory / "notes.json"


def format_stamp(when: datetime) -> str:
    """Day:month and 24-hour time, `dd:mm [hh:mm]`."""
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    local = when.astimezone()
    return f"{local:%d:%m [%H:%M]}"


def summary(body: str, limit: int = SUMMARY_LIMIT) -> str:
    lines = [part.strip() for part in body.splitlines()]
    text = next((part for part in lines if part), "")
    text = " ".join(text.split())
    if not text:
        return "empty note"
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def parse_created(note: dict) -> datetime:
    when = datetime.fromisoformat(note["created"])
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when


def _load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    raw = path.read_text(encoding="utf-8")
    if not raw.strip():
        return []
    data = json.loads(raw)
    notes = data.get("notes", [])
    if not isinstance(notes, list):
        raise ValueError("notes file is not a list")
    return notes


def _write(path: Path, notes: list[dict]) -> None:
    payload = json.dumps({"version": 1, "notes": notes}, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".notes-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _locked(fn):
    import fcntl

    path = notes_path()
    lock_path = path.with_name(path.name + ".lock")
    with lock_path.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            return fn(path)
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def list_notes() -> list[dict]:
    # No lock: _write replaces the file atomically, so a reader always sees one whole version,
    # and the waybar chip must never wait behind a writer.
    notes = _load(notes_path())
    notes.sort(key=lambda note: note.get("created", ""), reverse=True)
    return notes


def add_note(body: str, created: datetime | None = None) -> dict:
    if not body.strip():
        raise ValueError("empty note")
    when = created or datetime.now(timezone.utc)
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    from eureka.reboot import boot_id, schedule

    note = {"id": uuid4().hex, "created": when.isoformat(), "body": body, "queued_boot": boot_id()}

    def write(path: Path) -> dict:
        notes = _load(path)
        schedule(True)
        notes.append(note)
        _write(path, notes)
        return note

    return _locked(write)


def update_note(note_id: str, body: str) -> dict:
    if not body.strip():
        raise ValueError("empty note")

    def write(path: Path) -> dict:
        notes = _load(path)
        for note in notes:
            if note.get("id") == note_id:
                note["body"] = body
                _write(path, notes)
                return note
        raise KeyError(note_id)

    return _locked(write)


def delete_note(note_id: str) -> None:
    def write(path: Path) -> None:
        notes = _load(path)
        kept = [note for note in notes if note.get("id") != note_id]
        if len(kept) == len(notes):
            raise KeyError(note_id)
        _write(path, kept)
        if not any("queued_boot" in note for note in kept):
            from eureka.reboot import schedule

            schedule(False)

    _locked(write)


def get_note(note_id: str) -> dict | None:
    for note in list_notes():
        if note.get("id") == note_id:
            return note
    return None
