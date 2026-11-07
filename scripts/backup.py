#!/usr/bin/env python3
"""Online consistent backup: database snapshot + immutable referenced photos."""
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import tarfile
import tempfile
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath


def safe_relative(value):
    path = PurePosixPath(value)
    if not value or not path.parts or path.is_absolute() or '..' in path.parts or '\\' in value:
        raise ValueError('Unsafe relative path in photo metadata.')
    return path


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def create_backup(data_dir, photo_dir, backup_dir):
    os.umask(0o077)
    data_dir, photo_dir, backup_dir = [Path(p).resolve() for p in (data_dir, photo_dir, backup_dir)]
    database = data_dir / 'db.sqlite3'
    if not database.is_file():
        raise ValueError('No database found; start and initialize the application first.')
    supplied_secret = os.getenv('APP_SECRET_KEY', '').strip()
    secret = data_dir / 'secret_key'
    if supplied_secret:
        secret_value, secret_source = supplied_secret, 'environment'
    else:
        if not secret.is_file():
            raise ValueError('Missing secret_key and no APP_SECRET_KEY supplied; cannot create a recoverable backup.')
        secret_value, secret_source = secret.read_text().strip(), 'file'
    if len(secret_value) < 50:
        raise ValueError('Invalid application secret; at least 50 characters are required.')
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    destination = backup_dir / f'parcel-{stamp}-{uuid.uuid4().hex[:8]}.tar.gz'
    with tempfile.TemporaryDirectory(prefix='.snapshot-', dir=backup_dir) as temporary:
        stage = Path(temporary)
        copied_database = stage / 'db.sqlite3'
        with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=20)) as source:
            with closing(sqlite3.connect(copied_database)) as snapshot:
                source.backup(snapshot, pages=256, sleep=0.05)
                if snapshot.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise ValueError('Snapshot failed integrity_check.')
                if snapshot.execute('PRAGMA foreign_key_check').fetchone():
                    raise ValueError('Snapshot failed foreign_key_check.')
                rows = snapshot.execute('SELECT file_path, thumb_path FROM records_photo').fetchall()
                migrations = snapshot.execute('SELECT app, name FROM django_migrations ORDER BY app, name').fetchall()
                snapshot.execute('PRAGMA wal_checkpoint(TRUNCATE)')
                snapshot.execute('PRAGMA journal_mode=DELETE')
        relative_paths = {value for pair in rows for value in pair}
        for value in sorted(relative_paths):
            relative = safe_relative(value)
            source = (photo_dir / relative).resolve()
            if not source.is_relative_to(photo_dir) or not source.is_file():
                raise ValueError(f'Missing or invalid photo: {relative}')
            target = stage / 'photos' / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        if secret_source == 'file':
            (stage / 'secret_key').write_text(secret_value)
        files = {}
        for path in sorted(stage.rglob('*')):
            if path.is_file():
                files[path.relative_to(stage).as_posix()] = {'sha256': sha256(path), 'size': path.stat().st_size}
        manifest = {
            'format': 1, 'application': 'parcel-records', 'application_version': '1.0.0',
            'created_at': datetime.now(timezone.utc).isoformat(), 'migrations': migrations,
            'photo_rows': len(rows), 'secret_key_source': secret_source,
            'secret_key_sha256': hashlib.sha256(secret_value.encode()).hexdigest(),
            'files': files,
        }
        (stage / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        archive_temp = stage / 'result.tar.gz'
        with tarfile.open(archive_temp, 'w:gz') as archive:
            for name in ['manifest.json', *files.keys()]:
                archive.add(stage / name, arcname=name, recursive=False)
        os.replace(archive_temp, destination)
        destination.chmod(0o600)
    return destination


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', default=os.getenv('APP_DATA_DIR', '/data'))
    parser.add_argument('--photo-dir', default=os.getenv('APP_PHOTO_DIR', '/photos'))
    parser.add_argument('--backup-dir', default=os.getenv('APP_BACKUP_DIR', '/backups'))
    arguments = parser.parse_args()
    try:
        result = create_backup(arguments.data_dir, arguments.photo_dir, arguments.backup_dir)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f'Backup failed: {error}\n')
    print(result)
