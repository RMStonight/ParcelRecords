#!/usr/bin/env python3
import os
import sqlite3
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

if __name__ == '__main__':
    os.umask(0o077)
    # Fail before touching business data if a new release requires a different runtime.
    requirements = Path(__file__).resolve().parent.parent / 'requirements.txt'
    for line in requirements.read_text().splitlines():
        line = line.partition('#')[0].strip()
        if not line:
            continue
        package, separator, expected = line.partition('==')
        if not separator or not package or not expected:
            raise SystemExit('requirements.txt must pin each runtime dependency with ==.')
        try:
            actual = version(package)
        except PackageNotFoundError:
            actual = 'missing'
        if actual != expected:
            raise SystemExit(f'Runtime dependency mismatch: {package} expected {expected}, found {actual}. Build/import the matching runtime image before starting.')
    for key, default in [('APP_DATA_DIR', '/data'), ('APP_PHOTO_DIR', '/photos'), ('APP_BACKUP_DIR', '/backups')]:
        directory = Path(os.getenv(key, default))
        directory.mkdir(parents=True, exist_ok=True)
        if not os.access(directory, os.W_OK):
            raise SystemExit(f'{key} is not writable; run scripts/prepare.py and check UID/GID.')
    database = Path(os.getenv('APP_DATA_DIR', '/data')) / 'db.sqlite3'
    with sqlite3.connect(database, timeout=20) as connection:
        result = connection.execute('PRAGMA journal_mode=WAL').fetchone()[0]
        if result.lower() != 'wal':
            raise SystemExit('Unable to enable SQLite WAL on this filesystem.')
        connection.execute('PRAGMA synchronous=FULL')
    subprocess.run([sys.executable, 'manage.py', 'migrate', '--noinput'], check=True)
    subprocess.run([sys.executable, 'manage.py', 'collectstatic', '--noinput', '--clear'], check=True)
    command = sys.argv[1:]
    if not command:
        raise SystemExit('No application command supplied.')
    os.execvp(command[0], command)
