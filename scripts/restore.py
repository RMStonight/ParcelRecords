#!/usr/bin/env python3
"""Restore into empty directories, with the application stopped."""
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import tarfile
import tempfile
from contextlib import closing
from pathlib import Path

from backup import safe_relative, sha256


def restore_backup(archive_path, data_dir, photo_dir):
    os.umask(0o077)
    archive_path, data_dir, photo_dir = [Path(p).resolve() for p in (archive_path, data_dir, photo_dir)]
    if data_dir == photo_dir or data_dir in photo_dir.parents or photo_dir in data_dir.parents:
        raise ValueError('Data and photo directories must be separate.')
    for directory in (data_dir, photo_dir):
        directory.mkdir(parents=True, exist_ok=True)
        if any(directory.iterdir()):
            raise ValueError(f'Destination must be empty: {directory}')
    with tempfile.TemporaryDirectory(prefix='.restore-', dir=data_dir) as temporary:
        stage = Path(temporary)
        with tarfile.open(archive_path, 'r:gz') as archive:
            members = archive.getmembers()
            names = [member.name for member in members]
            if len(names) != len(set(names)) or 'manifest.json' not in names:
                raise ValueError('Invalid archive members.')
            for member in members:
                safe_relative(member.name)
                if not member.isfile():
                    raise ValueError('Only regular files are allowed in a backup.')
            manifest_member = archive.getmember('manifest.json')
            if manifest_member.size > 20 * 1024 * 1024:
                raise ValueError('Manifest exceeds the supported size.')
            manifest = json.load(archive.extractfile(manifest_member))
            if manifest.get('format') != 1 or manifest.get('application') != 'parcel-records':
                raise ValueError('Unsupported backup format.')
            files = manifest['files']
            if set(names) != {'manifest.json', *files.keys()} or 'db.sqlite3' not in files:
                raise ValueError('Archive does not match its manifest.')
            for name, metadata in files.items():
                relative = safe_relative(name)
                if name not in {'db.sqlite3', 'secret_key'} and relative.parts[0] != 'photos':
                    raise ValueError('Unexpected file in backup.')
                member = archive.getmember(name)
                if member.size != metadata['size']:
                    raise ValueError(f'Size mismatch: {name}')
                target = stage / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(member) as source, target.open('xb') as output:
                    shutil.copyfileobj(source, output)
                if sha256(target) != metadata['sha256']:
                    raise ValueError(f'Checksum mismatch: {name}')
        secret_source = manifest.get('secret_key_source')
        if secret_source == 'file':
            if not (stage / 'secret_key').is_file():
                raise ValueError('Backup is missing its required secret_key.')
            secret_value = (stage / 'secret_key').read_text().strip()
            supplied = os.getenv('APP_SECRET_KEY', '').strip()
            if supplied and supplied != secret_value:
                raise ValueError('APP_SECRET_KEY conflicts with the backed-up secret_key.')
        elif secret_source == 'environment':
            secret_value = os.getenv('APP_SECRET_KEY', '').strip()
            if not secret_value:
                raise ValueError('Restore requires the original APP_SECRET_KEY in the environment.')
        else:
            raise ValueError('Backup does not declare a valid secret_key_source.')
        if len(secret_value) < 50:
            raise ValueError('Invalid application secret in backup or environment.')
        expected_secret_hash = manifest.get('secret_key_sha256')
        if expected_secret_hash and hashlib.sha256(secret_value.encode()).hexdigest() != expected_secret_hash:
            raise ValueError('Application secret does not match the backup.')
        database = stage / 'db.sqlite3'
        with closing(sqlite3.connect(database)) as connection:
            if connection.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('Restored database failed integrity_check.')
            if connection.execute('PRAGMA foreign_key_check').fetchone():
                raise ValueError('Restored database failed foreign_key_check.')
            for row in connection.execute('SELECT file_path, thumb_path FROM records_photo'):
                for value in row:
                    if not (stage / 'photos' / safe_relative(value)).is_file():
                        raise ValueError('Backup is missing a referenced photo.')
            connection.execute('DELETE FROM django_session')
            connection.commit()
            connection.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            connection.execute('PRAGMA journal_mode=DELETE')
        staged_photos = stage / 'photos'
        if staged_photos.exists():
            for path in staged_photos.rglob('*'):
                if path.is_file():
                    target = photo_dir / path.relative_to(staged_photos)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(path, target)
        if (stage / 'secret_key').exists():
            shutil.copyfile(stage / 'secret_key', data_dir / 'secret_key')
        # Install the DB last: a partial photo copy never produces a usable partial app.
        os.replace(database, data_dir / 'db.sqlite3')
    return {'status': 'restored', 'sessions_invalidated': True, 'files': len(files)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive')
    parser.add_argument('--data-dir', default=os.getenv('APP_DATA_DIR', '/data'))
    parser.add_argument('--photo-dir', default=os.getenv('APP_PHOTO_DIR', '/photos'))
    arguments = parser.parse_args()
    try:
        result = restore_backup(arguments.archive, arguments.data_dir, arguments.photo_dir)
    except (OSError, ValueError, KeyError, tarfile.TarError, sqlite3.Error) as error:
        parser.exit(1, f'Restore failed: {error}\n')
    print(json.dumps(result))
