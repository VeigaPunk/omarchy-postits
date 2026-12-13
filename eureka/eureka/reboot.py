"""One user crontab entry, with pending work stored alongside the notes."""

import json
import os
import subprocess
import time
from pathlib import Path
from uuid import uuid4

from eureka.notes import _load, _locked, _write, delete_note, notes_path
from eureka.waybar import ping_waybar

HOME = Path.home()
ROOT = Path(__file__).resolve().parents[1]
SESSIONS = HOME / '.omp/agent/sessions'
ENTRY = '@reboot "$HOME/.local/bin/eureka" reboot # eureka:pending'


def boot_id():
    return Path('/proc/sys/kernel/random/boot_id').read_text().strip()


def schedule(enabled):
    # Called under the notes lock. Never replace an unreadable crontab.
    # Use the desktop user manager's PAM context even from a restricted terminal.
    command = ['systemd-run', '--user', '--pipe', '--wait', '--quiet',
               '--setenv=LC_ALL=C', 'crontab']
    result = subprocess.run([*command, '-l'], capture_output=True, text=True)
    if result.returncode and not result.stderr.startswith('no crontab for '):
        raise OSError(result.stderr.strip())
    lines = result.stdout.splitlines(keepends=True)
    kept = [line for line in lines if line.rstrip('\r\n') != ENTRY]
    if enabled:
        if kept and not kept[-1].endswith('\n'):
            kept[-1] += '\n'
        kept.append(ENTRY + '\n')
    if kept != lines:
        result = subprocess.run([*command, '-'], input=''.join(kept), text=True,
                                capture_output=True)
        if result.returncode:
            raise OSError(result.stderr.strip())


def after_boot():
    # Cron can start before the user manager and Wayland environment exist.
    os.environ['XDG_RUNTIME_DIR'] = f'/run/user/{os.getuid()}'
    subprocess.run(['systemctl', 'is-system-running', '--wait', '--quiet'])
    while subprocess.run(['systemctl', '--user', 'is-active', '--quiet', 'graphical-session.target'],
                         stderr=subprocess.DEVNULL).returncode:
        time.sleep(5)
    return subprocess.call(['systemd-run', '--user', '--collect', '--wait',
                            str(ROOT / 'bin/eureka'), 'drain'])


def claim(path):
    current = boot_id()
    notes = _load(path)
    for note in notes:
        if note.get('queued_boot', current) != current:
            # Consume before launch: a crash must not replay an agent's side effects.
            del note['queued_boot']
            _write(path, notes)
            return note
    schedule(any('queued_boot' in note for note in notes))
    return None


def recipient_store():
    # The eurekabutwwkd widget's notes file, resolved the way that widget resolves it.
    override = os.environ.get('EUREKABUTWWKD_NOTES_PATH')
    if override:
        return Path(override).expanduser()
    base = os.environ.get('XDG_DATA_HOME')
    return (Path(base).expanduser() if base else HOME / '.local/share') / 'eurekabutwwkd/notes.json'


def _fsync(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def deliver(note_id, session_id):
    """Export the run to HTML, save its link as a eurekabutwwkd note, then drop the eureka note.

    Raises before the delete on any failure, so the eureka note survives a failed export or save.
    """
    sessions = list(SESSIONS.glob(f'*/*_{session_id}.jsonl'))
    if len(sessions) != 1:
        raise FileNotFoundError(f'expected one session file for {session_id}, found {len(sessions)}')
    store = recipient_store()
    exports = store.parent / 'exports'
    exports.mkdir(parents=True, exist_ok=True)
    html = exports / f'{note_id}.html'
    result = subprocess.run([HOME / '.local/bin/omp', '--export', str(sessions[0]), str(html)],
                            capture_output=True, text=True)
    if result.returncode or not html.is_file() or not html.stat().st_size:
        raise OSError(f'export failed ({result.returncode}): {(result.stderr or result.stdout).strip()}')
    _fsync(html)
    _fsync(exports)
    link = html.as_uri()
    result = subprocess.run([HOME / '.local/bin/eurekabutwwkd', 'add', link], capture_output=True, text=True)
    if result.returncode:
        raise OSError(f'eurekabutwwkd save failed ({result.returncode}): {result.stderr.strip()}')
    saved = result.stdout.strip()
    _fsync(store)
    _fsync(store.parent)
    notes = json.loads(store.read_text(encoding='utf-8'))['notes']
    if not any(note.get('id') == saved and note.get('body') == link for note in notes):
        raise OSError(f'eurekabutwwkd note {saved!r} with {link} is not in {store}')
    delete_note(note_id)
    ping_waybar()
    return link


def drain():
    logs = notes_path().parent / 'runs'
    logs.mkdir(mode=0o700, exist_ok=True)
    env = os.environ.copy()
    env['PATH'] = f'{HOME}/.local/bin:{HOME}/.local/share/fnm/aliases/default/bin:' + env['PATH']
    failed = False
    while (note := _locked(claim)) is not None:
        session_id = str(uuid4())
        with (logs / (note['id'] + '.log')).open('xb') as log:
            result = subprocess.run(
                [HOME / '.local/bin/omp', '--print', '--wait-async', f'--session-id={session_id}',
                 '/skill:eurekabutwwkd'],
                cwd=ROOT, env=env, input=note['body'].encode(), stdout=log, stderr=subprocess.STDOUT,
            )
            log.write(f'\nOMP exit: {result.returncode}\n'.encode())
            failed |= result.returncode != 0
            try:
                log.write(f'Saved to eurekabutwwkd: {deliver(note["id"], session_id)}\n'.encode())
            except Exception as error:
                log.write(f'Kept eureka note, delivery failed: {error}\n'.encode())
                failed = True
    return int(failed)
