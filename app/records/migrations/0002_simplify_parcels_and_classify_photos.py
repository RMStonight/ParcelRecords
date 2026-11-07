from django.db import migrations, models
from django.db.models import F
from django.db.models.functions import Right


def preserve_numbers_and_use_suffix(apps, schema_editor):
    Parcel = apps.get_model('records', 'Parcel')
    # Keep the original for maintenance; never truncate the only copy of history.
    Parcel.objects.using(schema_editor.connection.alias).update(
        legacy_tracking_no=F('tracking_no'), tracking_no=Right('tracking_no', 4),
    )


class Migration(migrations.Migration):
    dependencies = [('records', '0001_initial')]
    operations = [
        migrations.RemoveConstraint(model_name='parcel', name='unique_active_tracking_direction'),
        migrations.AddField(model_name='parcel', name='legacy_tracking_no', field=models.CharField(blank=True, editable=False, max_length=64)),
        migrations.AlterField(model_name='parcel', name='contact_name', field=models.CharField(blank=True, editable=False, max_length=60, verbose_name='联系人')),
        migrations.AlterField(model_name='parcel', name='contact_phone', field=models.CharField(blank=True, editable=False, max_length=32, verbose_name='电话')),
        migrations.AlterField(model_name='parcel', name='company', field=models.CharField(blank=True, editable=False, max_length=100, verbose_name='单位')),
        migrations.AlterField(model_name='parcel', name='direction', field=models.CharField(choices=[('in', '收件'), ('out', '寄件')], default='in', max_length=3, verbose_name='类型')),
        migrations.AddField(model_name='photo', name='kind', field=models.CharField(choices=[('waybill', '运单照片'), ('parcel', '快递照片')], default='parcel', max_length=7, verbose_name='照片类型')),
        migrations.AddConstraint(model_name='photo', constraint=models.CheckConstraint(condition=models.Q(kind__in=['waybill', 'parcel']), name='valid_photo_kind')),
        # Reversal could collide after suffix duplicates have been recorded. Roll
        # back using the old release and its pre-upgrade backup, never guess.
        migrations.RunPython(preserve_numbers_and_use_suffix),
        migrations.AlterField(model_name='parcel', name='tracking_no', field=models.CharField(max_length=4, verbose_name='快递单号后四位')),
    ]
