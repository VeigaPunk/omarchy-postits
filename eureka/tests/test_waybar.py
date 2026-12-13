"""The waybar line must come back even when the store is busy or broken."""

import fcntl
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class WaybarLineTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'notes.json'

    def waybar_line(self):
        env = dict(os.environ, EUREKA_NOTES_PATH=str(self.path), EUREKA_NO_SIGNAL='1')
        result = subprocess.run([sys.executable, str(ROOT / 'bin' / 'eureka'), 'waybar'],
                                env=env, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_reads_while_a_writer_holds_the_lock(self):
        note = {'id': 'a', 'created': '2026-12-13T12:00:00+00:00', 'body': 'idea', 'queued_boot': 'x'}
        self.path.write_text(json.dumps({'version': 1, 'notes': [note]}))
        with self.path.with_name(self.path.name + '.lock').open('a+') as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            self.assertEqual(self.waybar_line()['text'], '1')

    def test_corrupt_store_keeps_the_chip(self):
        self.path.write_text('{"version": 1, "notes": [')
        item = self.waybar_line()
        self.assertEqual(item['class'], 'error')
        self.assertIn('JSONDecodeError', item['tooltip'])


if __name__ == '__main__':
    unittest.main()
