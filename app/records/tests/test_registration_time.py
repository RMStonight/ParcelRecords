"""Registration dates are server-owned; edit time is separate from delete/restore."""
import tempfile
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from records import services
from records.forms import ParcelForm
from records.models import AuditLog, Parcel, User
from records.tests.test_views import photo_upload


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class RegistrationTimeTests(TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        setting = override_settings(MEDIA_ROOT=temporary.name)
        setting.enable()
        self.addCleanup(setting.disable)
        self.owner = User.objects.create_user(username='private-login-owner', display_name='登记成员', password='1', must_change_password=False)
        self.other = User.objects.create_user(username='private-login-other', display_name='查看成员', password='1', must_change_password=False)
        self.dev = User.objects.create_user(username='private-login-dev', display_name='开发者', role='developer', password='1', must_change_password=False)
        self.admin = User.objects.create_user(username='private-login-admin', display_name='管理员', role='admin', password='1', must_change_password=False)
        self.registered = datetime(2026, 11, 7, 10, 0, tzinfo=ZoneInfo('Asia/Shanghai'))

    def data(self, **values):
        return {'direction': 'in', 'tracking_no': '1234', 'carrier': 'EMS', 'note': '', **values}

    def create(self):
        with patch('records.services.timezone.now', return_value=self.registered):
            return services.save_parcel(actor=self.owner, data=self.data())

    def test_edits_keep_registration_and_stale_or_unauthorized_saves_keep_edit_time(self):
        record = self.create()
        self.assertEqual(record.created_at, self.registered)
        self.assertIsNone(record.edited_at)
        first_edit = self.registered + timedelta(hours=1)
        second_edit = first_edit + timedelta(hours=1)
        with patch('records.services.timezone.now', return_value=first_edit):
            saved = services.save_parcel(actor=self.owner, parcel=record, expected_version=1, data={'note': '第一版'})
        self.assertEqual(saved.created_at, self.registered)
        self.assertEqual(saved.edited_at, first_edit)
        with patch('records.services.timezone.now', return_value=second_edit):
            with self.assertRaises(services.ConflictError):
                services.save_parcel(actor=self.owner, parcel=record, expected_version=1, data={'note': '过期提交'})
            with self.assertRaises(PermissionDenied):
                services.save_parcel(actor=self.other, parcel=saved, expected_version=2, data={'note': '越权'})
        saved.refresh_from_db()
        self.assertEqual(saved.edited_at, first_edit)
        self.assertEqual(saved.note, '第一版')
        self.assertEqual(AuditLog.objects.filter(action='parcel.update').count(), 1)
        with patch('records.services.timezone.now', return_value=second_edit):
            saved = services.save_parcel(actor=self.owner, parcel=saved, expected_version=2, data={'note': '第二版'})
        self.assertEqual(saved.edited_at, second_edit)
        self.assertEqual(saved.created_at, self.registered)

    def test_server_owned_dates_cannot_be_written_via_service_or_form(self):
        record = self.create()
        for field in ('occurred_at', 'created_at', 'updated_at', 'edited_at'):
            self.assertNotIn(field, ParcelForm().fields)
            with self.subTest(field=field), self.assertRaises(ValidationError):
                services.save_parcel(actor=self.owner, parcel=record, expected_version=1, data={field: self.registered})
        self.client.force_login(self.owner)
        with patch('records.services.timezone.now', return_value=self.registered):
            response = self.client.post(reverse('records:create'), self.data(tracking_no='5678',
                occurred_at='1999-01-01T00:00', created_at='1999-01-01T00:00', edited_at='1999-01-01T00:00'))
        self.assertEqual(response.status_code, 302)
        saved = Parcel.objects.get(tracking_no='5678')
        self.assertEqual(saved.created_at, self.registered)
        self.assertIsNone(saved.edited_at)

    def test_photo_edits_count_but_deletion_and_restore_do_not_change_latest_edit(self):
        record = self.create()
        latest = self.registered + timedelta(hours=2)
        with patch('records.services.timezone.now', return_value=latest):
            saved = services.save_parcel(actor=self.owner, parcel=record, expected_version=1, data={}, uploads=[photo_upload()])
        self.assertEqual(saved.edited_at, latest)
        with patch('records.services.timezone.now', return_value=latest + timedelta(hours=1)):
            deleted = services.delete_parcel(actor=self.dev, parcel=saved, expected_version=2)
            restored = services.restore_parcel(actor=self.dev, parcel=deleted, expected_version=3)
        self.assertEqual(restored.edited_at, latest)
        self.assertEqual(restored.created_at, self.registered)
        unedited = self.create()
        deleted = services.delete_parcel(actor=self.dev, parcel=unedited, expected_version=1)
        restored = services.restore_parcel(actor=self.dev, parcel=deleted, expected_version=2)
        self.assertIsNone(restored.edited_at)

    def test_registration_drives_order_filter_and_csv_despite_opposite_legacy_dates(self):
        first = self.create()
        last = self.create()
        next_day = self.create()
        start = self.registered.replace(hour=0)
        end = start + timedelta(days=1) - timedelta(microseconds=1)
        Parcel.objects.filter(pk=first.pk).update(created_at=start, occurred_at=start + timedelta(days=30))
        Parcel.objects.filter(pk=last.pk).update(created_at=end, occurred_at=start - timedelta(days=30))
        Parcel.objects.filter(pk=next_day.pk).update(created_at=start + timedelta(days=1), occurred_at=start)
        self.client.force_login(self.dev)
        query = {'from_date': '2026-11-07', 'to_date': '2026-11-07'}
        response = self.client.get('/', query)
        self.assertEqual([item.pk for item in response.context['page_obj']], [last.pk, first.pk])
        csv = self.client.get('/export.csv', query).content.decode('utf-8-sig')
        self.assertIn('登记时间', csv)
        self.assertNotIn('收寄时间', csv)
        self.assertIn('2026-11-07 00:00', csv)
        self.assertIn('2026-11-07 23:59', csv)
        self.assertEqual(len(csv.splitlines()), 3)

    def test_list_omits_expanders_usernames_and_edit_time_but_detail_shows_latest_edit(self):
        record = self.create()
        self.client.force_login(self.other)
        before = self.client.get(reverse('records:detail', args=[record.pk]))
        self.assertNotContains(before, '最新编辑时间')
        latest = self.registered + timedelta(hours=3)
        with patch('records.services.timezone.now', return_value=latest):
            record = services.save_parcel(actor=self.owner, parcel=record, expected_version=1, data={'note': '完整备注'})
        response = self.client.get('/')
        self.assertContains(response, '2026-11-07 10:00')
        for unwanted in ('展开内容', '收起内容', '登录用户名', self.owner.username, self.other.username, '最新编辑时间', '2026-11-07 13:00'):
            self.assertNotContains(response, unwanted)
        detail = self.client.get(reverse('records:detail', args=[record.pk]))
        self.assertContains(detail, '最新编辑时间')
        self.assertContains(detail, '2026-11-07 13:00:00')
        self.assertNotContains(detail, self.owner.username)
        self.assertEqual(self.client.get('/users/').status_code, 403)
        for manager in (self.admin, self.dev):
            self.client.force_login(manager)
            self.assertContains(self.client.get('/users/'), self.owner.username)

    def test_empty_display_name_does_not_fall_back_to_login_username(self):
        record = self.create()
        User.objects.filter(pk=self.owner.pk).update(display_name='')
        self.client.force_login(self.owner)
        for url in ('/', reverse('records:detail', args=[record.pk]), reverse('records:edit', args=[record.pk])):
            response = self.client.get(url)
            self.assertContains(response, '未命名用户')
            self.assertNotContains(response, self.owner.username)
