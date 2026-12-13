import json
import os
import signal
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from eureka import notes, reboot


class RebootTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.table = '0 8 * * * echo unrelated\n'
        self.prompts = []
        self.signals = []
        self.export_rc = 0
        self.save_rc = 0
        store = self.tmp / 'recipient' / 'notes.json'
        for target in (
            patch.dict(os.environ, EUREKA_NOTES_PATH=str(self.tmp / 'notes.json'),
                       EUREKABUTWWKD_NOTES_PATH=str(store)),
            patch.object(reboot, 'SESSIONS', self.tmp / 'sessions'),
            patch.object(subprocess, 'run', side_effect=self.run_fake),
        ):
            target.start()
            self.addCleanup(target.stop)
        self.boot = patch.object(reboot, 'boot_id', return_value='first').start()
        self.addCleanup(patch.stopall)
        self.store = store

    def run_fake(self, args, **kwargs):
        if args[-2:] == ['crontab', '-l']:
            return subprocess.CompletedProcess(args, 0, self.table)
        if args[-2:] == ['crontab', '-']:
            self.table = kwargs['input']
            return subprocess.CompletedProcess(args, 0)
        name = Path(args[0]).name
        if name == 'pkill':
            self.signals.append(args[1:])
            return subprocess.CompletedProcess(args, 0)
        if name == 'omp' and '--print' in args:
            self.assertEqual(args[-1], '/skill:eurekabutwwkd')
            session_id = next(a for a in args if str(a).startswith('--session-id=')).split('=', 1)[1]
            session = self.tmp / 'sessions' / '-Projects-eureka' / f'stamp_{session_id}.jsonl'
            session.parent.mkdir(parents=True, exist_ok=True)
            session.write_text('{}\n')
            self.prompts.append(kwargs['input'])
            return subprocess.CompletedProcess(args, 0)
        if name == 'omp' and args[1] == '--export':
            if not self.export_rc:
                Path(args[3]).write_text('<html>' + Path(args[2]).name + '</html>')
            return subprocess.CompletedProcess(args, self.export_rc, '', 'export broke')
        if name == 'eurekabutwwkd':
            self.assertEqual(args[1], 'add')
            if self.save_rc:
                return subprocess.CompletedProcess(args, self.save_rc, '', 'save broke')
            data = json.loads(self.store.read_text()) if self.store.exists() else {'notes': []}
            note_id = f'n{len(data["notes"])}'
            data['notes'].append({'id': note_id, 'body': args[2]})
            self.store.write_text(json.dumps(data))
            return subprocess.CompletedProcess(args, 0, note_id + '\n', '')
        raise AssertionError(args)

    def recipient(self):
        return [n['body'] for n in json.loads(self.store.read_text())['notes']] if self.store.exists() else []

    def test_one_shot(self):
        other = self.table
        with self.assertRaises(ValueError):
            notes.add_note('  ')
        self.assertEqual(self.table, other)
        first = notes.add_note('initial')
        body = '  $(echo nope)\n@file "quote" % é\n'
        notes.update_note(first['id'], body)
        notes.delete_note(notes.add_note('cancel')['id'])
        second = notes.add_note('second')
        self.assertEqual(self.table, other + reboot.ENTRY + '\n')
        reboot.drain()
        self.assertEqual(self.prompts, [])
        self.boot.return_value = 'next'
        self.assertEqual(reboot.drain(), 0)
        self.assertEqual(self.table, other)
        self.assertEqual(self.prompts, [body.encode(), b'second'])
        exports = self.store.parent / 'exports'
        self.assertEqual(self.recipient(), [(exports / f'{first["id"]}.html').as_uri(),
                                            (exports / f'{second["id"]}.html').as_uri()])
        self.assertEqual(notes.list_notes(), [])
        # One eureka chip refresh per delivered (deleted) note.
        self.assertEqual([args[0] for args in self.signals], ['-%d' % (signal.SIGRTMIN + 13)] * 2)

    def test_failed_export_or_save_keeps_note(self):
        for failure in ('export_rc', 'save_rc'):
            with self.subTest(failure):
                setattr(self, failure, 1)
                note = notes.add_note(failure)
                self.boot.return_value = failure
                self.assertEqual(reboot.drain(), 1)
                self.assertEqual([n['id'] for n in notes.list_notes()], [note['id']])
                self.assertEqual(self.recipient(), [])
                log = (self.tmp / 'runs' / f'{note["id"]}.log').read_text()
                self.assertIn('Kept eureka note, delivery failed', log)
                notes.delete_note(note['id'])
                setattr(self, failure, 0)


if __name__ == '__main__':
    unittest.main()
