"""Upgrade actual v1 records in a disposable database; never use deployment data."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

PROJECT = Path(__file__).resolve().parent.parent


def verify():
    sys.path.insert(0, str(PROJECT / 'app'))
    os.environ['DJANGO_SETTINGS_MODULE'] = 'parcel_project.settings'
    import django
    django.setup()
    from django.core.management import call_command
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    from django.utils import timezone

    call_command('migrate', 'records', '0001', verbosity=0)
    old = MigrationExecutor(connection).loader.project_state([('records', '0001_initial')]).apps
    User, Parcel, Photo = (old.get_model('records', name) for name in ('User', 'Parcel', 'Photo'))
    owner = User.objects.create(username='qa_owner', role='user', display_name='测试', password='!')
    active = Parcel.objects.create(owner=owner, tracking_no='SF00000012', direction='in', carrier='顺丰', contact_name='历史联系人', contact_phone='0123', company='历史单位', version=7)
    other = Parcel.objects.create(owner=owner, tracking_no='YT00000012', direction='in', carrier='圆通', contact_name='另一联系人')
    deleted_at = timezone.now()
    removed = Parcel.objects.create(owner=owner, tracking_no='SF90000012', direction='out', carrier='顺丰', contact_name='已删除', deleted_at=deleted_at)
    photo = Photo.objects.create(parcel=active, file_path='old/photo.jpg', thumb_path='old/thumb.jpg', original_name='old.heic', size=12, width=2, height=2)
    AuditLog = old.get_model('records', 'AuditLog')
    edit_times = [timezone.now() - timezone.timedelta(days=2), timezone.now() - timezone.timedelta(days=1)]
    for edit_time in edit_times:
        edit = AuditLog.objects.create(actor=owner, object_type='parcel', object_id=str(active.pk), action='parcel.update', summary='历史编辑')
        AuditLog.objects.filter(pk=edit.pk).update(created_at=edit_time)
    AuditLog.objects.create(actor=owner, object_type='parcel', object_id=str(active.pk), action='parcel.restore', summary='之后恢复')
    AuditLog.objects.create(actor=owner, object_type='parcel', object_id=str(removed.pk), action='parcel.delete', summary='仅删除')
    AuditLog.objects.create(actor=owner, object_type='parcel', object_id='invalid historical id', action='parcel.update', summary='历史异常编号')
    timestamp = active.updated_at
    registration = active.created_at
    historical_date = active.occurred_at
    call_command('migrate', verbosity=0)
    from records.models import Parcel as CurrentParcel, Photo as CurrentPhoto
    current = CurrentParcel.objects.get(pk=active.pk)
    assert current.tracking_no == '0012'
    assert current.created_at == registration and current.occurred_at == historical_date
    assert current.edited_at == edit_times[-1]
    assert CurrentParcel.objects.get(pk=removed.pk).edited_at is None
    assert CurrentParcel.objects.get(pk=other.pk).edited_at is None
    assert current.legacy_tracking_no == 'SF00000012'
    assert (current.contact_name, current.contact_phone, current.company) == ('历史联系人', '0123', '历史单位')
    assert current.owner_id == owner.pk and current.version == 7 and current.updated_at == timestamp
    assert CurrentParcel.objects.active().filter(tracking_no='0012', direction='in').count() == 2
    assert CurrentParcel.objects.get(pk=other.pk).legacy_tracking_no == 'YT00000012'
    assert CurrentParcel.objects.get(pk=removed.pk).deleted_at == deleted_at
    saved_photo = CurrentPhoto.objects.get(pk=photo.pk)
    assert saved_photo.kind == 'parcel' and saved_photo.file_path == 'old/photo.jpg'
    assert connection.cursor().execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert not connection.cursor().execute('PRAGMA foreign_key_check').fetchall()
    print('PASS v1-to-current upgrade: duplicate suffixes, original fields, registration/legacy timestamps, owner/version and photos preserved; latest edit recovered from edit audits only.')


if __name__ == '__main__':
    if sys.argv[1:] == ['--isolated-child']:
        verify()
    else:
        with tempfile.TemporaryDirectory(prefix='parcel-migration-') as temporary:
            env = dict(os.environ, APP_DATA_DIR=temporary + '/data', APP_PHOTO_DIR=temporary + '/photos', APP_SECRET_KEY='')
            sys.exit(subprocess.call([sys.executable, __file__, '--isolated-child'], env=env))
