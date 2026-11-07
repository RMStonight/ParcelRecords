"""Phone JPEGs can carry an MPF primary image plus an HDR auxiliary image."""
import io
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from records import services
from records.models import Parcel, Photo, User


def phone_jpeg(name='IMG_0001.JPG', content_type='image/jpeg'):
    exif = Image.Exif()
    exif[274] = 6
    exif[270] = 'private metadata'
    encoded = io.BytesIO()
    Image.new('RGB', (48, 32), 'red').save(
        encoded, 'MPO', save_all=True,
        append_images=[Image.new('RGB', (16, 8), 'blue')], exif=exif.tobytes(),
    )
    return SimpleUploadedFile(name, encoded.getvalue(), content_type=content_type)


class PhoneDecodeTests(SimpleTestCase):
    def test_mpf_jpeg_keeps_oriented_primary_and_strips_auxiliary_data(self):
        for name, mime in [('IMG_0001.JPG', 'image/jpeg'), ('IMG_0001.HEIC', 'image/heic')]:
            with self.subTest(name=name):
                upload = phone_jpeg(name, mime)
                with Image.open(io.BytesIO(upload.read())) as source:
                    self.assertEqual(source.format, 'MPO')
                    self.assertEqual(source.n_frames, 2)
                upload.seek(0)
                result = services._prepare_photo(upload)
                for key in ('full', 'thumb'):
                    with Image.open(io.BytesIO(result[key])) as image:
                        self.assertEqual(image.format, 'JPEG')
                        self.assertEqual(image.size, (32, 48))
                        self.assertEqual(getattr(image, 'n_frames', 1), 1)
                        self.assertGreater(image.getpixel((8, 8))[0], 220)
                        self.assertLess(image.getpixel((8, 8))[2], 30)
                        self.assertFalse(image.getexif())
                    self.assertNotIn(b'MPF\x00', result[key])

    def test_mpo_still_enforces_byte_and_primary_pixel_limits(self):
        with patch('records.services.MAX_PHOTO_PIXELS', 100), self.assertRaisesMessage(ValidationError, '2000 万像素'):
            services._prepare_photo(phone_jpeg())
        with patch('records.services.MAX_PHOTO_BYTES', 10), self.assertRaisesMessage(ValidationError, '5 MiB'):
            services._prepare_photo(phone_jpeg())

    def test_other_multiframe_formats_remain_rejected(self):
        for format in ('GIF', 'WEBP', 'PNG', 'TIFF'):
            with self.subTest(format=format):
                raw = io.BytesIO()
                Image.new('RGB', (24, 32), 'red').save(raw, format, save_all=True, append_images=[Image.new('RGB', (24, 32), 'blue')])
                with self.assertRaisesMessage(ValidationError, '动画或多页'):
                    services._prepare_photo(SimpleUploadedFile('sample', raw.getvalue()))

    def test_unsupported_format_error_names_the_detected_format(self):
        raw = io.BytesIO()
        Image.new('RGB', (8, 8), 'red').save(raw, 'PPM')
        with self.assertRaisesMessage(ValidationError, '识别为 PPM'):
            services._prepare_photo(SimpleUploadedFile('claimed.heic', raw.getvalue(), content_type='image/heic'))


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PhoneUploadRequestTests(TestCase):
    def test_mpf_jpeg_uploads_through_both_photo_fields(self):
        with tempfile.TemporaryDirectory(prefix='parcel-phone-') as directory, override_settings(MEDIA_ROOT=directory):
            owner = User.objects.create_user(username='phone-user', password='1', must_change_password=False)
            self.client.force_login(owner)
            response = self.client.post(reverse('records:create'), {
                'direction': 'in', 'tracking_no': '0023', 'carrier': '顺丰速运',
                'waybill_uploads': [phone_jpeg()], 'parcel_uploads': [phone_jpeg()],
            })
            self.assertEqual(response.status_code, 302)
            parcel = Parcel.objects.get()
            self.assertEqual(parcel.owner, owner)
            self.assertEqual(set(parcel.photos.values_list('kind', flat=True)), {'waybill', 'parcel'})
            self.assertEqual(Photo.objects.count(), 2)
            self.assertEqual(len(list(Path(directory).rglob('*.jpg'))), 4)
