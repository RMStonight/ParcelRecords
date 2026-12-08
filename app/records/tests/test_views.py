import io
import tempfile

from django.contrib.auth import SESSION_KEY
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from records import services
from records.forms import ParcelForm
from records.models import Parcel, Photo, User
from parcel_project.middleware import LoginThrottleMiddleware


def photo_upload(name='photo.png'):
    data = io.BytesIO()
    Image.new('RGB', (32, 24), '#95b8a9').save(data, 'PNG')
    return SimpleUploadedFile(name, data.getvalue(), content_type='image/png')


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class HttpBoundaryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username='owner', display_name='张三', password='Original-river-72!', must_change_password=False)
        cls.other = User.objects.create_user(username='other', display_name='李四', password='Original-stone-83!', must_change_password=False)
        cls.admin = User.objects.create_user(username='manager', display_name='管理员', role=User.Role.ADMIN, password='Original-cloud-94!', must_change_password=False)
        cls.dev = User.objects.create_user(username='developer', display_name='开发者', role=User.Role.DEVELOPER, password='Original-forest-65!', must_change_password=False)

    def setUp(self):
        LoginThrottleMiddleware.clear()
        self.addCleanup(LoginThrottleMiddleware.clear)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        settings = override_settings(MEDIA_ROOT=temp.name)
        settings.enable()
        self.addCleanup(settings.disable)
        self.parcel = services.save_parcel(actor=self.owner, data=self.data(tracking_no='0001'))
        self.other_parcel = services.save_parcel(actor=self.other, data=self.data(tracking_no='0002'))

    def data(self, **changes):
        data = {'direction': 'in', 'tracking_no': '0003', 'carrier': '顺丰速运', 'note': ''}
        data.update(changes)
        return data

    def post_data(self, **changes):
        data = self.data()
        data.update(changes)
        return data

    def test_new_uuid_instance_does_not_require_edit_version(self):
        form = ParcelForm(self.post_data())
        self.assertTrue(form.is_valid(), form.errors)
        self.assertFalse(form.fields['version'].required)

    def test_private_pages_redirect_anonymous_users(self):
        for url in ['/', '/users/', '/audit/', '/export.csv', reverse('records:detail', args=[self.parcel.pk])]:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response.url.startswith('/login/'))

    def test_all_users_read_all_active_records_and_own_scope(self):
        self.client.force_login(self.owner)
        response = self.client.get('/')
        self.assertContains(response, '0001')
        self.assertContains(response, '0002')
        response = self.client.get('/', {'scope': 'mine'})
        self.assertContains(response, '0001')
        self.assertNotContains(response, '0002')
        self.assertEqual(self.client.get('/', {'scope': 'all'}).status_code, 200)
        self.assertEqual(self.client.get(reverse('records:detail', args=[self.other_parcel.pk])).status_code, 200)

    def test_search_matches_note_and_invalid_filter_returns_400(self):
        services.save_parcel(actor=self.owner, parcel=self.parcel, expected_version=1, data={'note': '月末集中收件'})
        self.client.force_login(self.other)
        response = self.client.get('/', {'q': '月末'})
        self.assertContains(response, '0001')
        self.assertNotContains(response, '0002')
        self.assertEqual(self.client.get('/', {'from_date': '2026-11-06', 'to_date': '2026-01-01'}).status_code, 400)
        self.assertEqual(self.client.get('/', {'scope': 'unknown'}).status_code, 400)

    def test_create_binds_owner_and_preserves_normalization(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('records:create'), self.post_data(tracking_no=' ab 09 ', owner=self.other.pk, role='developer'))
        self.assertEqual(response.status_code, 302)
        saved = Parcel.objects.get(tracking_no='AB09')
        self.assertEqual(saved.owner_id, self.owner.pk)
        self.assertEqual(saved.version, 1)

    def test_admin_cannot_edit_someone_elses_record(self):
        self.client.force_login(self.admin)
        url = reverse('records:edit', args=[self.parcel.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, self.post_data(version=1)).status_code, 403)
        self.parcel.refresh_from_db()
        self.assertEqual(self.parcel.version, 1)

    def test_edit_stale_version_returns_409_preserving_input(self):
        self.client.force_login(self.owner)
        url = reverse('records:edit', args=[self.parcel.pk])
        response = self.client.post(url, self.post_data(tracking_no='0001', version=1, note='first'))
        self.assertEqual(response.status_code, 302)
        response = self.client.post(url, self.post_data(tracking_no='0001', version=1, note='保留这段输入'))
        self.assertContains(response, '保留这段输入', status_code=409)
        self.parcel.refresh_from_db()
        self.assertEqual(self.parcel.note, 'first')
        self.assertEqual(self.parcel.version, 2)

    def test_missing_version_does_not_modify_existing_record(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('records:edit', args=[self.parcel.pk]), self.post_data(tracking_no='0001'))
        self.assertEqual(response.status_code, 400)
        self.parcel.refresh_from_db()
        self.assertEqual(self.parcel.version, 1)

    def test_duplicate_suffix_creates_an_independent_record(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('records:create'), self.post_data(tracking_no=' 0 001 '))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Parcel.objects.filter(tracking_no='0001').count(), 2)

    def test_photo_is_private_and_deleted_parcel_photo_unavailable(self):
        saved = services.save_parcel(actor=self.owner, parcel=self.parcel, expected_version=1, data={}, uploads=[photo_upload()])
        photo = saved.photos.get()
        url = reverse('records:photo', args=[photo.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.other)
        response = self.client.get(url + '?size=thumb')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/jpeg')
        self.assertIn('no-store', response['Cache-Control'])
        self.assertTrue(b''.join(response.streaming_content).startswith(b'\xff\xd8'))
        response.close()
        self.assertEqual(self.client.get(url + '?size=../secret').status_code, 404)
        services.delete_parcel(actor=self.dev, parcel=saved, expected_version=saved.version)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.dev)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_photo_preview_page_obeys_session_and_soft_delete_rules(self):
        saved = services.save_parcel(actor=self.owner, parcel=self.parcel, expected_version=1, data={},
                                     uploads=[photo_upload('one.png'), photo_upload('two.png')])
        removed, retained = saved.photos.order_by('original_name')
        preview = reverse('records:photo_preview', args=[removed.pk])
        image_url = reverse('records:photo', args=[removed.pk])
        self.assertRedirects(self.client.get(preview), f'/login/?next={preview}', fetch_redirect_response=False)
        self.client.force_login(self.other)
        page = self.client.get(preview)
        self.assertContains(page, f'src="{image_url}"')
        self.assertIn('no-store', page['Cache-Control'])
        User.objects.filter(pk=self.other.pk).update(must_change_password=True)
        self.assertRedirects(self.client.get(preview), reverse('password_change'), fetch_redirect_response=False)

        self.client.force_login(self.dev)
        saved = services.save_parcel(actor=self.owner, parcel=saved, expected_version=saved.version,
                                     data={}, remove_photo_ids=[removed.pk])
        self.assertEqual(self.client.get(preview).status_code, 404)
        services.delete_parcel(actor=self.dev, parcel=saved, expected_version=saved.version)
        self.assertEqual(self.client.get(reverse('records:photo_preview', args=[retained.pk])).status_code, 404)

    def test_invalid_second_upload_rolls_back_record(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('records:create'), self.post_data(parcel_uploads=[photo_upload(), SimpleUploadedFile('bad.jpg', b'not an image', content_type='image/jpeg')]))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Parcel.objects.count(), 2)
        self.assertFalse(Photo.objects.exists())

    def test_streamed_file_limit_rejects_before_partial_mutation(self):
        self.client.force_login(self.owner)
        oversized = SimpleUploadedFile('large.jpg', b'x' * (5 * 1024 * 1024 + 1), content_type='image/jpeg')
        response = self.client.post(reverse('records:create'), self.post_data(parcel_uploads=[photo_upload(), oversized]))
        self.assertEqual(response.status_code, 413)
        self.assertContains(response, '0003', status_code=413)
        self.assertContains(response, '重新选择', status_code=413)
        self.assertEqual(Parcel.objects.count(), 2)
        self.assertFalse(Photo.objects.exists())

    def test_delete_requires_developer_and_post_then_restore(self):
        url = reverse('records:delete', args=[self.parcel.pk])
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(url, {'version': 1}).status_code, 403)
        self.client.force_login(self.dev)
        self.assertEqual(self.client.get(url).status_code, 405)
        confirmation = self.client.post(url, {'version': 1})
        self.assertEqual(confirmation.status_code, 200)
        self.parcel.refresh_from_db()
        self.assertIsNone(self.parcel.deleted_at)
        self.assertEqual(self.parcel.version, 1)
        self.assertEqual(self.client.post(url, {'version': 1, 'confirm': 'yes'}).status_code, 302)
        self.parcel.refresh_from_db()
        self.assertIsNotNone(self.parcel.deleted_at)
        response = self.client.get('/', {'trash': '1'})
        self.assertContains(response, self.parcel.tracking_no)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse('records:detail', args=[self.parcel.pk])).status_code, 404)
        self.assertEqual(self.client.get('/', {'trash': '1'}).status_code, 403)
        self.client.force_login(self.dev)
        self.assertEqual(self.client.post(reverse('records:restore', args=[self.parcel.pk]), {'version': self.parcel.version}).status_code, 302)
        self.parcel.refresh_from_db()
        self.assertIsNone(self.parcel.deleted_at)

    def test_six_uploads_fail_together_with_a_useful_form_error(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('records:create'), self.post_data(
            parcel_uploads=[photo_upload(f'photo-{i}.png') for i in range(6)]))
        self.assertContains(response, '每次最多 5 张', status_code=413)
        self.assertContains(response, '0003', status_code=413)
        self.assertEqual(Parcel.objects.count(), 2)
        self.assertFalse(Photo.objects.exists())

    def test_delete_confirmation_preserves_version_and_rechecks_permission(self):
        url = reverse('records:delete', args=[self.parcel.pk])
        self.client.force_login(self.dev)
        self.assertEqual(self.client.post(url, {'version': 1}).status_code, 200)
        services.save_parcel(actor=self.owner, parcel=self.parcel, expected_version=1, data={'note': 'newer'})
        self.assertEqual(self.client.post(url, {'version': 1, 'confirm': 'yes'}).status_code, 409)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(url, {'version': 2, 'confirm': 'yes'}).status_code, 403)
        self.parcel.refresh_from_db()
        self.assertIsNone(self.parcel.deleted_at)
        self.assertEqual(self.parcel.version, 2)
        self.assertEqual(self.parcel.note, 'newer')

    def test_csrf_rejects_write_and_logout_is_post_only(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        self.assertEqual(client.post(reverse('records:create'), self.post_data()).status_code, 403)
        self.assertEqual(client.get(reverse('logout')).status_code, 405)
        self.assertEqual(client.post(reverse('logout')).status_code, 403)
        self.assertIn(SESSION_KEY, client.session)
        client.get('/')
        response = client.post(reverse('logout'), {'csrfmiddlewaretoken': client.cookies['csrftoken'].value})
        self.assertEqual(response.status_code, 302)
        self.assertNotIn(SESSION_KEY, client.session)

    def test_manager_cannot_create_admin_or_reset_privileged_account(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse('records:user_create'), {'username': 'new-member', 'display_name': '新同事', 'role': 'admin', 'password': '1', 'password_confirm': '1'})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(username='new-member').exists())
        for user in (self.admin, self.dev):
            self.assertEqual(self.client.get(reverse('records:user_reset', args=[user.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('records:user_edit', args=[self.owner.pk])).status_code, 403)

    def test_reset_revokes_previous_session_and_forces_new_password(self):
        owner_client = Client()
        owner_client.force_login(self.owner)
        self.client.force_login(self.admin)
        response = self.client.post(reverse('records:user_reset', args=[self.owner.pk]), {'password': '1', 'password_confirm': '1'})
        self.assertEqual(response.status_code, 302)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.must_change_password)
        self.assertTrue(owner_client.get('/').url.startswith('/login/'))
        self.assertTrue(owner_client.login(username=self.owner.username, password='1'))
        self.assertEqual(owner_client.get('/').url, '/password/')
        response = owner_client.post('/password/', {'current_password': '1', 'new_password': '2', 'password_confirm': '2'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(owner_client.get('/').status_code, 200)
        self.owner.refresh_from_db()
        self.assertFalse(self.owner.must_change_password)

    def test_normal_user_cannot_access_management_audit_or_export(self):
        self.client.force_login(self.owner)
        for url in ['/users/', '/users/new/', '/audit/', '/export.csv']:
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_developer_pages_and_csv_formula_guard(self):
        services.save_parcel(actor=self.owner, parcel=self.parcel, expected_version=1, data={'tracking_no': '0012', 'note': '=HYPERLINK("https://example.invalid")'})
        self.client.force_login(self.dev)
        for url in ['/users/', '/users/new/', '/audit/', reverse('records:user_edit', args=[self.owner.pk]), reverse('records:user_reset', args=[self.owner.pk])]:
            self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.get('/export.csv')
        self.assertEqual(response.status_code, 200)
        text = response.content.decode('utf-8-sig')
        self.assertIn("'0012", text)
        self.assertNotIn("联系人", text)
        self.assertNotIn("电话", text)
        self.assertNotIn("单位", text)
        self.assertIn("'=HYPERLINK", text)

    def test_html_escapes_user_input(self):
        services.save_parcel(actor=self.owner, parcel=self.parcel, expected_version=1, data={'note': '<script>alert(1)</script>'})
        self.client.force_login(self.other)
        response = self.client.get(reverse('records:detail', args=[self.parcel.pk]))
        self.assertContains(response, '&lt;script&gt;alert(1)&lt;/script&gt;')
        self.assertNotContains(response, '<script>alert(1)</script>')
