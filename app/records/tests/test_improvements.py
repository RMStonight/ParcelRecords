"""Regression coverage for suffix records, classified uploads and permissive passwords."""
import io
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from records import services
from records.forms import ParcelForm
from records.models import AuditLog, Parcel, Photo, User


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ImprovementTests(TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.photos = Path(temporary.name)
        setting = override_settings(MEDIA_ROOT=self.photos)
        setting.enable()
        self.addCleanup(setting.disable)
        self.dev = User.objects.create_user(username='dev', role='developer', password='start', must_change_password=False)
        self.owner = User.objects.create_user(username='owner', password='start', must_change_password=False)

    def data(self, **values):
        return {'tracking_no': '0012', 'carrier': '顺丰速运', **values}

    def upload(self, format='PNG', **options):
        data = io.BytesIO()
        image = Image.new('RGB', (48, 32), 'red')
        # pillow-heif's encoder reads orientation from EXIF bytes (not an Exif object).
        if isinstance(options.get('exif'), Image.Exif):
            options['exif'] = options['exif'].tobytes()
        image.save(data, format, **options)
        # Deliberately wrong extension/MIME: the decoder, not the client, is authoritative.
        return SimpleUploadedFile('photo.bin', data.getvalue(), content_type='application/octet-stream')

    def test_defaults_removed_fields_and_exact_suffix(self):
        self.assertEqual(ParcelForm()['direction'].value(), 'in')
        record = services.save_parcel(actor=self.owner, data=self.data())
        self.assertEqual(record.direction, 'in')
        self.assertEqual(record.contact_name, '')
        for value in ('1', '12345', '', 'SF123456789'):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                services.save_parcel(actor=self.owner, data=self.data(tracking_no=value))
        for field in ('contact_name', 'contact_phone', 'company', 'legacy_tracking_no'):
            self.assertNotIn(field, ParcelForm().fields)
            with self.subTest(field=field), self.assertRaises(ValidationError):
                services.save_parcel(actor=self.owner, parcel=record, expected_version=1, data={field: 'forged'})
        record.refresh_from_db()
        self.assertEqual(record.version, 1)

    def test_each_supported_format_is_reencoded_and_metadata_stripped(self):
        for format in sorted(services.PHOTO_FORMATS):
            with self.subTest(format=format):
                exif = Image.Exif()
                exif[0x010e] = 'private metadata'
                record = services.save_parcel(actor=self.owner, data=self.data(), waybill_uploads=[self.upload(format, exif=exif)])
                photo = record.photos.get()
                self.assertEqual(photo.kind, Photo.Kind.WAYBILL)
                with Image.open(services.safe_photo_path(photo.file_path)) as image:
                    self.assertEqual(image.format, 'JPEG')
                    self.assertEqual(image.size, (48, 32))
                    self.assertFalse(image.getexif())

    def test_heif_uses_primary_still_not_first_frame(self):
        record = services.save_parcel(actor=self.owner, data=self.data(), uploads=[self.upload(
            'HEIF', save_all=True, append_images=[Image.new('RGB', (32, 48), 'blue')], primary_index=1)])
        with Image.open(services.safe_photo_path(record.photos.get().file_path)) as image:
            self.assertEqual(image.size, (32, 48))
            self.assertGreater(image.getpixel((10, 10))[2], 200)

    def test_orientation_and_transparency_survive_conversion(self):
        exif = Image.Exif()
        exif[274] = 6
        for format in ('JPEG', 'HEIF'):
            with self.subTest(format=format):
                record = services.save_parcel(actor=self.owner, data=self.data(), uploads=[self.upload(format, exif=exif)])
                with Image.open(services.safe_photo_path(record.photos.get().file_path)) as image:
                    self.assertEqual(image.size, (32, 48))
                    self.assertFalse(image.getexif())
        raw = io.BytesIO()
        Image.new('RGBA', (10, 10), (255, 0, 0, 0)).save(raw, 'PNG')
        record = services.save_parcel(actor=self.owner, data=self.data(), uploads=[SimpleUploadedFile('transparent.png', raw.getvalue())])
        with Image.open(services.safe_photo_path(record.photos.get().file_path)) as image:
            self.assertTrue(all(channel >= 250 for channel in image.getpixel((5, 5))))

    def test_animation_and_broken_heic_reject_both_groups_atomically(self):
        candidates = [self.upload('GIF', save_all=True, append_images=[Image.new('RGB', (48, 32), 'blue')]),
                      SimpleUploadedFile('broken.heic', b'\x00\x00\x00\x18ftypheicinvalid'),
                      SimpleUploadedFile('fake.heic', b'<svg xmlns="http://www.w3.org/2000/svg"/>')]
        for upload in candidates:
            with self.subTest(file=upload.name), self.assertRaises(ValidationError):
                services.save_parcel(actor=self.owner, data=self.data(), uploads=[self.upload()], waybill_uploads=[upload])
        self.assertFalse(Parcel.objects.exists())
        self.assertFalse(Photo.objects.exists())
        self.assertEqual(list(self.photos.rglob('*.jpg')), [])

    def test_photo_groups_share_limit_and_replacement_uses_current_version(self):
        record = services.save_parcel(actor=self.owner, data=self.data(),
            uploads=[self.upload() for _ in range(3)], waybill_uploads=[self.upload() for _ in range(2)])
        self.assertEqual(record.photos.filter(kind='parcel').count(), 3)
        self.assertEqual(record.photos.filter(kind='waybill').count(), 2)
        with self.assertRaises(ValidationError):
            services.save_parcel(actor=self.owner, parcel=record, expected_version=1, data={}, waybill_uploads=[self.upload()])
        removed = record.photos.filter(kind='parcel').first()
        updated = services.save_parcel(actor=self.owner, parcel=record, expected_version=1, data={},
            remove_photo_ids=[removed.pk], waybill_uploads=[self.upload()])
        self.assertEqual(updated.photos.active().count(), 5)
        self.assertEqual(updated.photos.active().filter(kind='waybill').count(), 3)
        self.assertTrue(services.safe_photo_path(removed.file_path).exists())
        with self.assertRaises(services.ConflictError):
            services.save_parcel(actor=self.owner, parcel=record, expected_version=1, data={}, uploads=[self.upload()])
        self.assertEqual(Photo.objects.count(), 6)
        self.assertEqual(AuditLog.objects.filter(action='parcel.update').count(), 1)

    def test_classified_upload_post_and_total_limit(self):
        self.client.force_login(self.owner)
        data = self.data(direction='out',
                         waybill_uploads=[self.upload('HEIF'), self.upload('TIFF')],
                         parcel_uploads=[self.upload('AVIF'), self.upload('BMP')])
        response = self.client.post(reverse('records:create'), data)
        self.assertEqual(response.status_code, 302)
        record = Parcel.objects.get()
        self.assertEqual(record.photos.filter(kind='waybill').count(), 2)
        self.assertEqual(record.photos.filter(kind='parcel').count(), 2)
        self.assertEqual(record.direction, 'out')
        response = self.client.get(response.url)
        self.assertContains(response, '运单照片')
        self.assertContains(response, '快递照片')
        for group in response.context['photo_groups']:
            self.assertTrue(all(p.kind == group['kind'] for p in group['photos']))
        response = self.client.post(reverse('records:create'), self.data(direction='in',
            waybill_uploads=[self.upload() for _ in range(3)], parcel_uploads=[self.upload() for _ in range(3)]))
        self.assertEqual(response.status_code, 413)
        self.assertEqual(Parcel.objects.count(), 1)
        self.assertEqual(Photo.objects.count(), 4)

    def test_short_common_numeric_and_username_passwords_are_accepted(self):
        account = services.create_account(actor=self.dev, username='newuser', display_name='新用户', password='1')
        self.assertTrue(account.must_change_password)
        self.assertTrue(account.check_password('1'))
        for password in ('password', 'newuser', '中文', ' '):
            account = services.change_own_password(actor=account, new_password=password)
            self.assertTrue(account.check_password(password))
        services.reset_account_password(actor=self.dev, target=account, password='2')
        account.refresh_from_db()
        self.assertTrue(account.must_change_password)
        self.assertTrue(account.check_password('2'))

    def test_empty_passwords_fail_in_every_service(self):
        count = AuditLog.objects.count()
        for password in ('', None):
            with self.assertRaises(ValidationError):
                services.create_account(actor=self.dev, username='newuser', display_name='新用户', password=password)
            with self.assertRaises(ValidationError):
                services.reset_account_password(actor=self.dev, target=self.owner, password=password)
            with self.assertRaises(ValidationError):
                services.change_own_password(actor=self.owner, new_password=password)
        self.assertEqual(AuditLog.objects.count(), count)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password('start'))


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class BootstrapPasswordTests(TestCase):
    def test_bootstrap_accepts_short_password_but_not_empty(self):
        with patch('records.management.commands.bootstrap_developer.getpass', side_effect=['', '']), self.assertRaises(CommandError):
            call_command('bootstrap_developer', username='dev', display_name='开发者', stdout=io.StringIO())
        self.assertFalse(User.objects.exists())
        with patch('records.management.commands.bootstrap_developer.getpass', side_effect=['1', '1']):
            call_command('bootstrap_developer', username='dev', display_name='开发者', stdout=io.StringIO())
        self.assertTrue(User.objects.get().check_password('1'))
