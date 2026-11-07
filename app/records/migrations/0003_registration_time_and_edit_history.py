import uuid

from django.db import migrations, models
from django.utils import timezone


def recover_latest_edit(apps, schema_editor):
    """Use actual edit audits, not a delete/restore's updated_at timestamp."""
    Parcel = apps.get_model('records', 'Parcel')
    AuditLog = apps.get_model('records', 'AuditLog')
    alias = schema_editor.connection.alias
    edits = (AuditLog.objects.using(alias).filter(object_type='parcel', action='parcel.update')
             .order_by().values('object_id').annotate(last_edit=models.Max('created_at')))
    for edit in edits.iterator(chunk_size=500):
        try:
            parcel_id = uuid.UUID(edit['object_id'])
        except (ValueError, TypeError, AttributeError):
            continue
        Parcel.objects.using(alias).filter(pk=parcel_id).update(edited_at=edit['last_edit'])


class Migration(migrations.Migration):
    dependencies = [('records', '0002_simplify_parcels_and_classify_photos')]
    operations = [
        migrations.AddField(model_name='parcel', name='edited_at',
            field=models.DateTimeField(blank=True, editable=False, null=True, verbose_name='最新编辑时间')),
        migrations.AlterField(model_name='parcel', name='occurred_at',
            field=models.DateTimeField(default=timezone.now, editable=False, verbose_name='历史收寄时间')),
        migrations.AlterModelOptions(name='parcel', options={'ordering': ['-created_at', '-id']}),
        migrations.RemoveIndex(model_name='parcel', name='parcel_active_date_idx'),
        migrations.RemoveIndex(model_name='parcel', name='parcel_owner_date_idx'),
        migrations.AddIndex(model_name='parcel', index=models.Index(fields=['deleted_at', '-created_at'], name='parcel_active_created_idx')),
        migrations.AddIndex(model_name='parcel', index=models.Index(fields=['owner', 'deleted_at', '-created_at'], name='parcel_owner_created_idx')),
        migrations.RunPython(recover_latest_edit, migrations.RunPython.noop),
    ]
