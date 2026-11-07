"""Search, carrier compatibility and private list previews at HTTP/service boundaries."""
import tempfile
from urllib.parse import parse_qs

from django.core.exceptions import ValidationError
from django.db import connection
from django.test import RequestFactory, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from records import services, views
from records.forms import ParcelForm
from records.models import AuditLog, Parcel, User
from records.tests.test_views import photo_upload


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ListEnhancementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username='zhang.san', display_name='张三', password='1', must_change_password=False)
        cls.other = User.objects.create_user(username='li.si', display_name='李四', password='1', must_change_password=False)
        cls.dev = User.objects.create_user(username='dev', display_name='开发者', role='developer', password='1', must_change_password=False)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        setting = override_settings(MEDIA_ROOT=temporary.name)
        setting.enable()
        self.addCleanup(setting.disable)
        self.client.force_login(self.other)

    def create(self, owner=None, **values):
        return services.save_parcel(actor=owner or self.owner,
            data={'tracking_no': '1234', 'carrier': '顺丰速运', **values})

    def post_data(self, **values):
        return {'direction': 'in', 'tracking_no': '1234', 'carrier': '顺丰速运',
                'note': '', **values}

    def ids(self, response):
        self.assertEqual(response.status_code, 200)
        return [record.pk for record in response.context['page_obj']]

    def test_global_and_person_search_match_display_name_without_username_lookup(self):
        expected = self.create()
        self.create(owner=self.other)
        for field in ('q', 'owner_name'):
            for term in ('张', ' 张三 '):
                with self.subTest(field=field, term=term):
                    self.assertEqual(self.ids(self.client.get('/', {field: term})), [expected.pk])
        for field in ('q', 'owner_name'):
            self.assertEqual(self.ids(self.client.get('/', {field: 'zhang.san'})), [])
        self.assertEqual(self.ids(self.client.get('/', {'owner_name': '不存在'})), [])
        self.assertEqual(self.ids(self.client.get('/', {'owner_name': '张', 'scope': 'mine'})), [])
        # Disabling an account must not hide its already shared records.
        services.update_account(actor=self.dev, target=self.owner, display_name='张三', role='user', is_active=False)
        self.assertEqual(self.ids(self.client.get('/', {'owner_name': '张'})), [expected.pk])

    def test_person_filter_combines_with_text_type_date_and_export(self):
        expected = self.create(direction='out', note='设备寄送')
        Parcel.objects.filter(pk=expected.pk).update(created_at=timezone.datetime(2026, 11, 7, 11, tzinfo=timezone.get_current_timezone()))
        self.create(direction='in', note='设备寄送')
        self.create(owner=self.other, direction='out', note='设备寄送')
        removed = self.create(direction='out', note='设备寄送')
        services.delete_parcel(actor=self.dev, parcel=removed, expected_version=1)
        params = {'owner_name': '张', 'q': '设备', 'direction': 'out', 'from_date': '2026-11-07', 'to_date': '2026-11-07'}
        self.assertEqual(self.ids(self.client.get('/', params)), [expected.pk])
        self.assertEqual(self.client.get('/export.csv', params).status_code, 403)
        self.assertEqual(self.client.get('/', {**params, 'trash': '1'}).status_code, 403)
        self.client.force_login(self.dev)
        response = self.client.get('/export.csv', params)
        self.assertEqual(response.status_code, 200)
        rows = response.content.decode('utf-8-sig').splitlines()
        self.assertEqual(len(rows), 2)
        self.assertIn('张三', rows[1])
        self.assertNotIn('李四', rows[1])
        self.assertEqual(self.client.get('/', {'owner_name': 'x' * 61}).status_code, 400)

    def test_pagination_is_25_and_retains_filters_with_stable_order(self):
        when = timezone.now()
        records = [self.create(note='同一批次') for _ in range(26)]
        # Exercise all ordering tie breakers, not random creation times.
        Parcel.objects.update(created_at=when)
        expected = sorted((r.pk for r in records), reverse=True)
        params = {'owner_name': '张', 'q': '批次', 'direction': 'in', 'scope': 'all'}
        first = self.client.get('/', params)
        self.assertEqual(self.ids(first), expected[:25])
        self.assertContains(first, '共 26 条')
        self.assertContains(first, '每页最多 25 条')
        self.assertEqual(parse_qs(first.context['page_query']), {key: [value] for key, value in params.items()})
        last = self.client.get('/', {**params, 'page': 2})
        self.assertEqual(self.ids(last), expected[25:])
        self.assertNotIn('page', parse_qs(last.context['page_query']))
        self.assertEqual(self.ids(self.client.get('/', {**params, 'page': 'bad'})), expected[:25])
        self.assertEqual(self.ids(self.client.get('/', {**params, 'page': 999})), expected[25:])

    def test_carrier_choice_is_checked_by_form_and_service_without_partial_write(self):
        self.assertTrue(ParcelForm(self.post_data(carrier='其他快递')).is_valid())
        form = ParcelForm(self.post_data(carrier='任意伪造公司'))
        self.assertFalse(form.is_valid())
        self.assertIn('carrier', form.errors)
        response = self.client.post(reverse('records:create'), self.post_data(carrier='任意伪造公司'))
        self.assertEqual(response.status_code, 400)
        with self.assertRaises(ValidationError):
            self.create(carrier='任意伪造公司')
        self.assertEqual(Parcel.objects.count(), 0)
        self.assertEqual(AuditLog.objects.count(), 0)
        response = self.client.post(reverse('records:create'), self.post_data(carrier='京东快递'))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Parcel.objects.get().carrier, '京东快递')

    def test_legacy_carrier_can_be_kept_but_not_forged_or_copied_to_new_record(self):
        legacy = Parcel.objects.create(owner=self.other, tracking_no='6677', carrier='历史本地物流')
        self.assertTrue(ParcelForm(self.post_data(carrier=legacy.carrier, version=1), instance=legacy).is_valid())
        response = self.client.post(reverse('records:edit', args=[legacy.pk]), self.post_data(carrier=legacy.carrier, version=1, note='只改备注'))
        self.assertEqual(response.status_code, 302)
        legacy.refresh_from_db()
        self.assertEqual(legacy.carrier, '历史本地物流')
        self.assertEqual(legacy.version, 2)
        with self.assertRaises(ValidationError):
            self.create(carrier=legacy.carrier)
        legacy.carrier = '伪造已保存值'
        with self.assertRaises(ValidationError):
            services.save_parcel(actor=self.other, parcel=legacy, expected_version=2, data={'carrier': legacy.carrier})
        saved = services.save_parcel(actor=self.other, parcel=legacy, expected_version=2, data={'carrier': '其他快递'})
        self.assertEqual(saved.carrier, '其他快递')
        self.assertEqual(saved.version, 3)
        self.assertNotIn('历史本地物流', dict(ParcelForm(instance=saved).fields['carrier'].choices))

    def test_list_only_previews_effective_photos_and_escapes_full_note(self):
        record = services.save_parcel(actor=self.owner, data={'tracking_no': '3322', 'carrier': 'EMS', 'note': '<script>danger()</script>\n完整备注'},
            waybill_uploads=[photo_upload('waybill.png')], uploads=[photo_upload('box.png'), photo_upload('removed.png')])
        removed = record.photos.get(original_name='removed.png')
        record = services.save_parcel(actor=self.owner, parcel=record, expected_version=1, data={}, remove_photo_ids=[removed.pk])
        response = self.client.get('/')
        row = response.context['page_obj'][0]
        self.assertEqual(len(row.list_photos), 2)
        self.assertEqual([len(group['photos']) for group in row.list_photo_groups], [1, 1])
        self.assertNotContains(response, str(removed.pk))
        self.assertContains(response, '&lt;script&gt;danger()&lt;/script&gt;')
        self.assertNotContains(response, '<script>danger()</script>')
        for photo in row.list_photos:
            url = reverse('records:photo', args=[photo.pk])
            self.assertContains(response, url + '?size=thumb')
            image = self.client.get(url)
            self.assertEqual(image.status_code, 200)
            image.close()
        services.delete_parcel(actor=self.dev, parcel=record, expected_version=record.version)
        self.client.force_login(self.dev)
        trash = self.client.get('/', {'trash': '1'})
        self.assertContains(trash, '已删除记录不显示照片')
        for photo in row.list_photos:
            self.assertNotContains(trash, str(photo.pk))
            self.assertEqual(self.client.get(reverse('records:photo', args=[photo.pk])).status_code, 404)

    def test_photo_query_is_batched_and_limited_to_current_page(self):
        for i in range(26):
            record = self.create(tracking_no=f'{i:04}')
            # Metadata is sufficient for this query test; it never reads a photo file.
            record.photos.create(file_path=f'{i}.jpg', thumb_path=f'{i}.thumb.jpg', original_name=f'{i}.png', width=20, height=20, size=123)
        request = RequestFactory().get('/')
        request.user = self.other
        with CaptureQueriesContext(connection) as queries:
            response = views.parcel_list(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(queries), 3, [q['sql'] for q in queries])
        self.assertIn('LIMIT 25', queries[1]['sql'])
        self.assertIn('records_photo', queries[2]['sql'])
        self.assertEqual(response.content.decode().count('data-photo-preview '), 25)
