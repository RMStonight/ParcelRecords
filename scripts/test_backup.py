import io
import json
import os
import shutil
import sqlite3
import tarfile
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch

from backup import create_backup, sha256
from restore import restore_backup


class BackupTests(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {'APP_SECRET_KEY': ''})
        environment.start()
        self.addCleanup(environment.stop)
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.data, self.photos, self.backups = [self.root / s for s in ('data', 'photos', 'backups')]
        self.data.mkdir()
        (self.photos / '2026').mkdir(parents=True)
        (self.data / 'secret_key').write_text('a' * 64)
        (self.photos / '2026/a.jpg').write_bytes(b'normalized-photo-bytes')
        (self.photos / '2026/a-thumb.jpg').write_bytes(b'thumb-bytes')
        with closing(sqlite3.connect(self.data / 'db.sqlite3')) as connection:
            connection.execute('PRAGMA journal_mode=WAL')
            connection.executescript('''
              CREATE TABLE records_photo(file_path TEXT, thumb_path TEXT);
              CREATE TABLE django_migrations(app TEXT, name TEXT);
              CREATE TABLE django_session(session_key TEXT);
              INSERT INTO records_photo VALUES('2026/a.jpg','2026/a-thumb.jpg');
              INSERT INTO django_migrations VALUES('records','0001_initial');
              INSERT INTO django_session VALUES('old-session');
            ''')

    def test_roundtrip_and_sessions_invalidated(self):
        archive = create_backup(self.data, self.photos, self.backups)
        result = restore_backup(archive, self.root / 'restored-data', self.root / 'restored-photos')
        self.assertTrue(result['sessions_invalidated'])
        self.assertEqual((self.root / 'restored-photos/2026/a.jpg').read_bytes(), b'normalized-photo-bytes')
        with closing(sqlite3.connect(self.root / 'restored-data/db.sqlite3')) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM django_session').fetchone()[0], 0)
            self.assertEqual(connection.execute('PRAGMA integrity_check').fetchone()[0], 'ok')

    def test_refuses_existing_destinations(self):
        archive = create_backup(self.data, self.photos, self.backups)
        with self.assertRaisesRegex(ValueError, 'empty'):
            restore_backup(archive, self.data, self.photos)

    def test_missing_photo_aborts_backup(self):
        (self.photos / '2026/a.jpg').unlink()
        with self.assertRaisesRegex(ValueError, 'Missing'):
            create_backup(self.data, self.photos, self.backups)
        self.assertEqual(list(self.backups.glob('*.tar.gz')), [])

    def test_missing_or_invalid_secret_aborts_backup(self):
        for value in (None, 'too-short'):
            with self.subTest(value=value):
                if value is None:
                    (self.data / 'secret_key').unlink()
                else:
                    (self.data / 'secret_key').write_text(value)
                with self.assertRaisesRegex(ValueError, 'secret'):
                    create_backup(self.data, self.photos, self.backups)
                self.assertEqual(list(self.backups.glob('*.tar.gz')), [])

    def test_environment_secret_takes_precedence_and_must_match_on_restore(self):
        original_secret = 'environment-secret-' * 4
        with patch.dict(os.environ, {'APP_SECRET_KEY': original_secret}):
            archive = create_backup(self.data, self.photos, self.backups)
        with tarfile.open(archive) as source:
            self.assertNotIn('secret_key', source.getnames())
            manifest = json.load(source.extractfile('manifest.json'))
            self.assertEqual(manifest['secret_key_source'], 'environment')
        for value in ('', 'different-secret-' * 4):
            with self.subTest(value=bool(value)), patch.dict(os.environ, {'APP_SECRET_KEY': value}):
                with self.assertRaises(ValueError):
                    restore_backup(archive, self.root / 'env-data', self.root / 'env-photos')
                self.assertEqual(list((self.root / 'env-data').iterdir()), [])
                self.assertEqual(list((self.root / 'env-photos').iterdir()), [])
        with patch.dict(os.environ, {'APP_SECRET_KEY': original_secret}):
            restore_backup(archive, self.root / 'env-data', self.root / 'env-photos')

    def rewrite_archive(self, original, name, transform):
        with tarfile.open(original) as source:
            contents = {m.name: source.extractfile(m).read() for m in source.getmembers()}
        manifest = json.loads(contents.pop('manifest.json'))
        transform(manifest, contents)
        contents['manifest.json'] = json.dumps(manifest).encode()
        destination = self.backups / name
        with tarfile.open(destination, 'w:gz') as target:
            for path, data in contents.items():
                member = tarfile.TarInfo(path)
                member.size = len(data)
                target.addfile(member, io.BytesIO(data))
        return destination

    def test_restore_rejects_missing_required_secret_before_installing(self):
        archive = create_backup(self.data, self.photos, self.backups)
        def remove_secret(manifest, files):
            manifest['files'].pop('secret_key')
            files.pop('secret_key')
        broken = self.rewrite_archive(archive, 'no-secret.tar.gz', remove_secret)
        with self.assertRaisesRegex(ValueError, 'secret_key'):
            restore_backup(broken, self.root / 'no-key-data', self.root / 'no-key-photos')
        self.assertEqual(list((self.root / 'no-key-data').iterdir()), [])
        self.assertEqual(list((self.root / 'no-key-photos').iterdir()), [])

    def test_invalid_database_references_abort_backup(self):
        with closing(sqlite3.connect(self.data / 'db.sqlite3')) as connection:
            connection.executescript('''
              CREATE TABLE parent(id INTEGER PRIMARY KEY);
              CREATE TABLE child(parent_id INTEGER REFERENCES parent(id));
              INSERT INTO child VALUES(999);
            ''')
        with self.assertRaisesRegex(ValueError, 'foreign_key_check'):
            create_backup(self.data, self.photos, self.backups)
        self.assertEqual(list(self.backups.glob('*.tar.gz')), [])

    def test_restore_checks_foreign_keys_even_with_valid_file_hashes(self):
        original = create_backup(self.data, self.photos, self.backups)
        def corrupt_reference(manifest, files):
            database = self.root / 'corrupt.sqlite3'
            database.write_bytes(files['db.sqlite3'])
            with closing(sqlite3.connect(database)) as connection:
                connection.executescript('''
                  CREATE TABLE parent(id INTEGER PRIMARY KEY);
                  CREATE TABLE child(parent_id INTEGER REFERENCES parent(id));
                  INSERT INTO child VALUES(999);
                ''')
            files['db.sqlite3'] = database.read_bytes()
            manifest['files']['db.sqlite3'] = {'sha256': sha256(database), 'size': database.stat().st_size}
        broken = self.rewrite_archive(original, 'invalid-fk.tar.gz', corrupt_reference)
        with self.assertRaisesRegex(ValueError, 'foreign_key_check'):
            restore_backup(broken, self.root / 'fk-data', self.root / 'fk-photos')
        self.assertEqual(list((self.root / 'fk-data').iterdir()), [])
        self.assertEqual(list((self.root / 'fk-photos').iterdir()), [])

    def test_backup_uses_snapshot_when_source_changes_during_photo_copy(self):
        copyfile = shutil.copyfile
        changed = False
        def concurrent_change(source, target, *args, **kwargs):
            nonlocal changed
            if not changed and Path(source).is_relative_to(self.photos):
                changed = True
                (self.photos / 'new.jpg').write_bytes(b'new-photo')
                with closing(sqlite3.connect(self.data / 'db.sqlite3')) as connection:
                    connection.executescript('''
                      ALTER TABLE records_photo ADD COLUMN deleted_at TEXT;
                      UPDATE records_photo SET deleted_at='2026-11-06';
                      INSERT INTO records_photo VALUES('new.jpg','new.jpg',NULL);
                    ''')
            return copyfile(source, target, *args, **kwargs)
        with patch('backup.shutil.copyfile', side_effect=concurrent_change):
            archive = create_backup(self.data, self.photos, self.backups)
        self.assertTrue(changed)
        restore_backup(archive, self.root / 'snapshot-data', self.root / 'snapshot-photos')
        with closing(sqlite3.connect(self.root / 'snapshot-data/db.sqlite3')) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM records_photo').fetchone()[0], 1)
        self.assertTrue((self.root / 'snapshot-photos/2026/a.jpg').is_file())
        self.assertFalse((self.root / 'snapshot-photos/new.jpg').exists())
        # A later backup must still include the now-soft-deleted original photo.
        archive = create_backup(self.data, self.photos, self.backups)
        with tarfile.open(archive) as source:
            self.assertIn('photos/2026/a.jpg', source.getnames())
            self.assertIn('photos/new.jpg', source.getnames())

    def test_tampered_and_traversal_archives_rejected(self):
        original = create_backup(self.data, self.photos, self.backups)
        tampered = self.backups / 'tampered.tar.gz'
        with tarfile.open(original) as source, tarfile.open(tampered, 'w:gz') as target:
            for member in source.getmembers():
                data = source.extractfile(member).read()
                if member.name.endswith('a.jpg'):
                    data = b'x' * len(data)
                target.addfile(member, io.BytesIO(data))
        with self.assertRaisesRegex(ValueError, 'Checksum'):
            restore_backup(tampered, self.root / 'bad-data', self.root / 'bad-photos')
        traversal = self.backups / 'traversal.tar.gz'
        with tarfile.open(traversal, 'w:gz') as target:
            for name, data in [('manifest.json', b'{}'), ('../outside', b'bad')]:
                member = tarfile.TarInfo(name)
                member.size = len(data)
                target.addfile(member, io.BytesIO(data))
        with self.assertRaisesRegex(ValueError, 'Unsafe'):
            restore_backup(traversal, self.root / 'tr-data', self.root / 'tr-photos')


if __name__ == '__main__':
    unittest.main()
