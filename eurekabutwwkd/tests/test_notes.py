"""Store, stamp, and waybar payload. No window and no network."""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys

sys.path.insert(0, str(ROOT))

from eurekabutwwkd.notes import add_note, delete_note, format_stamp, list_notes, summary, update_note
from eurekabutwwkd.waybar import payload


class NotesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["EUREKABUTWWKD_NOTES_PATH"] = str(Path(self.tmp.name) / "notes.json")
        os.environ["EUREKABUTWWKD_NO_SIGNAL"] = "1"

    def tearDown(self):
        self.tmp.cleanup()

    def test_stamp_is_day_then_month(self):
        when = datetime(2026, 1, 5, 12, 0, tzinfo=timezone.utc)
        local = when.astimezone()
        stamp = format_stamp(when)
        self.assertEqual(stamp, f"{local:%d:%m [%H:%M]}")
        self.assertRegex(stamp, r"^\d{2}:\d{2} \[\d{2}:\d{2}\]$")
        day, rest = stamp.split(":", 1)
        self.assertEqual(int(day), local.day)
        self.assertEqual(int(rest[:2]), local.month)

    def test_summary_is_one_short_line(self):
        self.assertEqual(summary("  buy milk\n\nand bread  "), "buy milk")
        long = "word " * 40
        brief = summary(long)
        self.assertLessEqual(len(brief), 72)
        self.assertTrue(brief.endswith("…"))

    def test_roundtrip_keeps_created_time(self):
        created = datetime(2026, 10, 17, 18, 4, tzinfo=timezone.utc)
        note = add_note("tray paste", created=created)
        self.assertEqual(len(list_notes()), 1)
        update_note(note["id"], "tray paste\nstill local")
        again = list_notes()[0]
        self.assertEqual(again["created"], note["created"])
        self.assertEqual(again["body"], "tray paste\nstill local")
        self.assertEqual(format_stamp(created), format_stamp(datetime.fromisoformat(again["created"])))
        delete_note(note["id"])
        self.assertEqual(list_notes(), [])

    def test_empty_is_rejected_and_file_stays_private(self):
        with self.assertRaises(ValueError):
            add_note("   \n")
        add_note("one")
        path = Path(os.environ["EUREKABUTWWKD_NOTES_PATH"])
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["version"], 1)

    def test_waybar_counts_local_notes(self):
        self.assertEqual(payload()["class"], "empty")
        add_note("remember the milk")
        item = payload()
        self.assertEqual(item["class"], "notes")
        self.assertIn("1", item["text"])
        self.assertIn("remember the milk", item["tooltip"])
        self.assertRegex(item["tooltip"].splitlines()[1], r"\d{2}:\d{2} \[\d{2}:\d{2}\]")

    def waybar_line(self) -> dict:
        result = subprocess.run(
            [sys.executable, str(ROOT / "bin" / "eurekabutwwkd"), "waybar"],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_waybar_reads_while_a_writer_holds_the_lock(self):
        add_note("written before the lock")
        path = Path(os.environ["EUREKABUTWWKD_NOTES_PATH"])
        with path.with_name(path.name + ".lock").open("a+") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            self.assertEqual(self.waybar_line()["text"], "1")

    def test_corrupt_store_keeps_the_chip(self):
        Path(os.environ["EUREKABUTWWKD_NOTES_PATH"]).write_text('{"version": 1, "notes": [', encoding="utf-8")
        item = self.waybar_line()
        self.assertEqual(item["class"], "error")
        self.assertIn("JSONDecodeError", item["tooltip"])


if __name__ == "__main__":
    unittest.main()
