"""Isolated file-backed SQLite WAL, concurrency and backup/restore verification."""
import io
import json
import os
import sqlite3
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT / 'app'))
sys.path.insert(0, str(PROJECT / 'scripts'))

with tempfile.TemporaryDirectory(prefix='parcel-wal-integration-') as temporary:
    root = Path(temporary)
    data, photos = root / 'source-data', root / 'source-photos'
    data.mkdir()
    photos.mkdir()
    os.environ['APP_DATA_DIR'] = str(data)
    os.environ['APP_PHOTO_DIR'] = str(photos)
    os.environ['DJANGO_SETTINGS_MODULE'] = 'parcel_project.settings'
    # Exercise the persisted secret path, not a process-supplied secret.
    os.environ.pop('APP_SECRET_KEY', None)
    with sqlite3.connect(data / 'db.sqlite3') as database:
        assert database.execute('PRAGMA journal_mode=WAL').fetchone()[0] == 'wal'

    import django
    django.setup()
    from django.contrib.sessions.backends.db import SessionStore
    from django.contrib.sessions.models import Session
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.management import call_command
    from django.db import close_old_connections, connections
    from PIL import Image
    from records.models import AuditLog, Parcel, User
    from records.services import ConflictError, change_own_password, create_account, save_parcel
    from backup import create_backup, sha256
    from restore import restore_backup

    call_command('migrate', interactive=False, verbosity=0)
    password = 'Probe!UniquePassword664'
    with patch('records.management.commands.bootstrap_developer.getpass', side_effect=[password, password]):
        call_command('bootstrap_developer', username='developer', display_name='开发者', stdout=io.StringIO())
    developer = User.objects.get(role='developer')
    user = create_account(actor=developer, username='ordinary', display_name='记录人', password=password)
    user = change_own_password(actor=user, new_password='Probe!ChangedPassword776')
    image = io.BytesIO()
    Image.new('RGB', (800, 600), (42, 98, 177)).save(image, 'JPEG')
    waybill = io.BytesIO()
    Image.new('RGB', (600, 800), 'white').save(waybill, 'HEIF')
    parcel = save_parcel(
        actor=user,
        data={'direction': 'in', 'tracking_no': ' 0001 ', 'carrier': '顺丰速运'},
        uploads=[SimpleUploadedFile('probe.jpg', image.getvalue(), content_type='image/jpeg')],
        waybill_uploads=[SimpleUploadedFile('waybill.heic', waybill.getvalue(), content_type='image/heic')],
    )
    assert parcel.version == 1
    barrier = threading.Barrier(2)

    def concurrent_edit(label):
        close_old_connections()
        try:
            actor = User.objects.get(pk=user.pk)
            stale = Parcel.objects.get(pk=parcel.pk)
            assert stale.version == 1
            barrier.wait(timeout=10)
            try:
                changed = save_parcel(actor=actor, parcel=stale, expected_version=1, data={'note': label})
                return {'result': 'saved', 'version': changed.version, 'label': label}
            except ConflictError:
                return {'result': 'conflict', 'label': label}
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(concurrent_edit, ['thread-A', 'thread-B']))
    assert sorted(item['result'] for item in outcomes) == ['conflict', 'saved'], outcomes
    parcel.refresh_from_db()
    assert parcel.version == 2
    assert parcel.note == next(item['label'] for item in outcomes if item['result'] == 'saved')
    assert AuditLog.objects.filter(action='parcel.create').count() == 1
    assert AuditLog.objects.filter(action='parcel.update').count() == 1

    session = SessionStore()
    session['_auth_user_id'] = str(user.pk)
    session['_auth_user_backend'] = 'django.contrib.auth.backends.ModelBackend'
    session['_auth_user_hash'] = user.get_session_auth_hash()
    session.save()
    assert Session.objects.count() == 1
    with sqlite3.connect(data / 'db.sqlite3') as database:
        journal = database.execute('PRAGMA journal_mode').fetchone()[0]
        assert journal == 'wal'

    archive = create_backup(data, photos, root / 'backups')
    restored_data, restored_photos = root / 'restored-data', root / 'restored-photos'
    result = restore_backup(archive, restored_data, restored_photos)
    assert result['sessions_invalidated'] is True
    with sqlite3.connect(restored_data / 'db.sqlite3') as database:
        integrity = database.execute('PRAGMA integrity_check').fetchone()[0]
        foreign_keys = database.execute('PRAGMA foreign_key_check').fetchall()
        assert integrity == 'ok'
        assert foreign_keys == []
        assert database.execute('SELECT COUNT(*) FROM records_user').fetchone()[0] == 2
        restored_record = database.execute('SELECT tracking_no, version, note FROM records_parcel').fetchone()
        assert restored_record == ('0001', 2, parcel.note)
        rows = database.execute('SELECT file_path, thumb_path FROM records_photo').fetchall()
        assert len(rows) == 2
        assert set(row[0] for row in database.execute('SELECT kind FROM records_photo')) == {'waybill', 'parcel'}
        restored_sessions = database.execute('SELECT COUNT(*) FROM django_session').fetchone()[0]
        assert restored_sessions == 0
        assert database.execute("SELECT COUNT(*) FROM records_auditlog WHERE action='parcel.update'").fetchone()[0] == 1
    for pair in rows:
        for relative in pair:
            assert (restored_photos / relative).is_file()
            assert sha256(restored_photos / relative) == sha256(photos / relative)
            with Image.open(restored_photos / relative) as image:
                image.verify()
    assert (restored_data / 'secret_key').read_bytes() == (data / 'secret_key').read_bytes()
    assert Session.objects.count() == 1, 'Restore should not touch the live source.'
    connections.close_all()
    print(json.dumps({
        'migrations': 'actual app migrations completed',
        'database': 'file-backed SQLite',
        'journal_mode': journal,
        'thread_connections': 'independent Django connections',
        'concurrent_outcomes': outcomes,
        'final_version': parcel.version,
        'parcel_audit_rows': {'create': 1, 'update': 1},
        'backup_restore': result,
        'restored_integrity': integrity,
        'foreign_key_violations': len(foreign_keys),
        'restored_photo_rows': len(rows),
        'restored_photo_files_verified': sum(len(pair) for pair in rows),
        'source_sessions': 1,
        'restored_sessions': restored_sessions,
        'persisted_secret_preserved': True,
        'bugs_found': [],
    }, ensure_ascii=False, indent=2))
