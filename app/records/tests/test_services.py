import io
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image, PngImagePlugin

from records.models import AuditLog, Parcel, Photo, User
from records.services import (
    ConflictError, change_own_password, create_account, delete_parcel,
    reset_account_password, restore_parcel, safe_photo_path, save_parcel,
    update_account,
)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ServiceTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.media = override_settings(MEDIA_ROOT=Path(self.temp.name))
        self.media.enable()
        self.addCleanup(self.media.disable)
        self.developer = self.user("developer", "developer")
        self.admin = self.user("admin", "admin")
        self.owner = self.user("owner")
        self.other = self.user("other")

    def user(self, username, role="user"):
        return User.objects.create_user(username=username, display_name=username, role=role, password="Initial!Pass604", must_change_password=False)

    def data(self, **changes):
        values = dict(direction="in", tracking_no=" ab 12 ", carrier="顺丰速运", note="")
        values.update(changes)
        return values

    def parcel(self, **options):
        return save_parcel(actor=self.owner, data=self.data(), **options)

    def image(self, *, size=(100, 60), name="sample.png", format="PNG"):
        image = Image.new("RGBA", size, (120, 80, 160, 100))
        buffer = io.BytesIO()
        metadata = PngImagePlugin.PngInfo()
        metadata.add_text("private-location", "must be stripped")
        if format != "PNG":
            image = image.convert("RGB")
        image.save(buffer, format, pnginfo=metadata)
        return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")

    def test_create_owns_record_and_normalizes_scanner_input(self):
        parcel = self.parcel()
        self.assertEqual(parcel.owner, self.owner)
        self.assertEqual(parcel.tracking_no, "AB12")
        self.assertEqual(parcel.version, 1)
        audit = AuditLog.objects.get(action="parcel.create")
        self.assertEqual(audit.actor, self.owner)
        self.assertNotIn("张三", audit.summary)

    def test_admin_has_no_extra_record_edit_privilege(self):
        parcel = self.parcel()
        for actor in (self.other, self.admin):
            with self.subTest(role=actor.role), self.assertRaises(PermissionDenied):
                save_parcel(actor=actor, parcel=parcel, expected_version=1, data={"note": "unauthorized"})
        current = save_parcel(actor=self.developer, parcel=parcel, expected_version=1, data={"note": "corrected"})
        self.assertEqual(current.version, 2)
        self.assertEqual(current.owner, self.owner)

    def test_owner_and_version_cannot_be_forged_in_payload(self):
        for field, value in (("owner", self.other), ("owner_id", self.other.pk), ("version", 999), ("deleted_at", None)):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                save_parcel(actor=self.owner, data=self.data(**{field: value}))
        self.assertFalse(Parcel.objects.exists())

    def test_stale_edit_does_not_overwrite_or_add_audit(self):
        stale = self.parcel()
        current = save_parcel(actor=self.owner, parcel=stale, expected_version=1, data={"note": "first"})
        audit_count = AuditLog.objects.count()
        with self.assertRaises(ConflictError):
            save_parcel(actor=self.owner, parcel=stale, expected_version=1, data={"note": "second"})
        current.refresh_from_db()
        self.assertEqual(current.note, "first")
        self.assertEqual(AuditLog.objects.count(), audit_count)

    def test_duplicate_suffix_allowed_in_both_directions(self):
        self.parcel()
        save_parcel(actor=self.other, data=self.data(tracking_no="AB12"))
        save_parcel(actor=self.other, data=self.data(direction="out"))
        self.assertEqual(Parcel.objects.count(), 3)

    def test_soft_delete_restore_with_same_suffix_and_stale_versions(self):
        original = self.parcel()
        with self.assertRaises(PermissionDenied):
            delete_parcel(actor=self.owner, parcel=original, expected_version=1)
        deleted = delete_parcel(actor=self.developer, parcel=original, expected_version=1)
        self.assertEqual(deleted.version, 2)
        self.assertFalse(Parcel.objects.active().exists())
        with self.assertRaises(ConflictError):
            save_parcel(actor=self.owner, parcel=deleted, expected_version=2, data={"note": "cannot edit deleted"})
        replacement = self.parcel()
        with self.assertRaises(ConflictError):
            restore_parcel(actor=self.developer, parcel=deleted, expected_version=1)
        restored = restore_parcel(actor=self.developer, parcel=deleted, expected_version=2)
        self.assertIsNone(restored.deleted_at)
        self.assertEqual(restored.version, 3)
        self.assertTrue(Parcel.objects.active().filter(pk=replacement.pk).exists())

    def test_fresh_actor_checked_against_disable_and_role_change(self):
        User.objects.filter(pk=self.owner.pk).update(is_active=False)
        with self.assertRaises(PermissionDenied):
            self.parcel()
        User.objects.filter(pk=self.admin.pk).update(role="user")
        with self.assertRaises(PermissionDenied):
            create_account(actor=self.admin, username="newuser", display_name="新用户", password="Other!Password964")

    def test_account_creation_and_reset_boundaries(self):
        ordinary = create_account(actor=self.admin, username="newuser", display_name="新用户", password="Other!Password964")
        self.assertTrue(ordinary.must_change_password)
        self.assertTrue(ordinary.check_password("Other!Password964"))
        for actor, role in ((self.admin, "admin"), (self.admin, "developer"), (self.developer, "developer"), (self.owner, "user")):
            with self.subTest(actor=actor.role, role=role), self.assertRaises(PermissionDenied):
                create_account(actor=actor, username="forbidden", display_name="禁止", password="Other!Password964", role=role)
        other_admin = create_account(actor=self.developer, username="newadmin", display_name="管理员二", password="Other!Password964", role="admin")
        for target in (self.admin, other_admin, self.developer):
            with self.subTest(target=target.username), self.assertRaises(PermissionDenied):
                reset_account_password(actor=self.admin, target=target, password="Reset!Password964")
        old_auth_hash = self.owner.get_session_auth_hash()
        updated = reset_account_password(actor=self.admin, target=self.owner, password="Reset!Password964")
        self.assertTrue(updated.must_change_password)
        self.assertNotEqual(old_auth_hash, updated.get_session_auth_hash())
        self.assertFalse(AuditLog.objects.filter(summary__contains="Password").exists())

    def test_forced_password_change_blocks_work_until_completed(self):
        User.objects.filter(pk=self.owner.pk).update(must_change_password=True)
        with self.assertRaises(PermissionDenied):
            self.parcel()
        changed = change_own_password(actor=self.owner, new_password="Changed!Password964")
        self.assertFalse(changed.must_change_password)
        self.assertTrue(changed.check_password("Changed!Password964"))
        self.parcel()

    def test_only_developer_manages_roles_and_cannot_disable_self(self):
        with self.assertRaises(PermissionDenied):
            update_account(actor=self.admin, target=self.other, display_name="changed", role="user", is_active=False)
        for role in ("developer", "admin"):
            with self.subTest(role=role), self.assertRaises(PermissionDenied):
                update_account(actor=self.developer, target=self.developer, display_name="changed", role=role, is_active=False)
        changed = update_account(actor=self.developer, target=self.other, display_name="停用", role="admin", is_active=False)
        self.assertFalse(changed.is_active)
        self.assertEqual(changed.role, "admin")

    def test_photos_are_normalized_private_and_soft_removed(self):
        parcel = self.parcel(uploads=[self.image(size=(3000, 1000))])
        photo = parcel.photos.get()
        path = safe_photo_path(photo.file_path)
        with Image.open(path) as stored:
            self.assertEqual(stored.format, "JPEG")
            self.assertEqual(stored.mode, "RGB")
            self.assertLessEqual(max(stored.size), 2560)
            self.assertNotIn("private-location", stored.info)
            self.assertFalse(stored.getexif())
        with Image.open(safe_photo_path(photo.thumb_path)) as thumbnail:
            self.assertLessEqual(max(thumbnail.size), 480)
        current = save_parcel(actor=self.owner, parcel=parcel, expected_version=1, data={}, remove_photo_ids=[photo.pk])
        self.assertEqual(current.photos.active().count(), 0)
        self.assertTrue(path.is_file())
        self.assertIn("移除 1 张", AuditLog.objects.filter(action="parcel.update").get().summary)

    def test_fake_image_invalid_format_and_image_limits_rejected(self):
        candidates = (
            SimpleUploadedFile("looks-like.jpg", b"<svg>fake</svg>", content_type="image/jpeg"),
            self.image(format="PPM", name="unsupported.ppm"),
            SimpleUploadedFile("large.jpg", b"0" * (5 * 1024 * 1024 + 1)),
        )
        for candidate in candidates:
            with self.subTest(name=candidate.name), self.assertRaises(ValidationError):
                self.parcel(uploads=[candidate])
        with patch("records.services.MAX_PHOTO_PIXELS", 99), self.assertRaises(ValidationError):
            self.parcel(uploads=[self.image(size=(10, 10))])
        with self.assertRaises(ValidationError):
            self.parcel(uploads=[self.image() for _ in range(6)])
        self.assertFalse(Parcel.objects.exists())
        self.assertFalse(Photo.objects.exists())

    def test_photo_limit_and_foreign_photo_removal_preserve_records(self):
        parcel = self.parcel(uploads=[self.image() for _ in range(5)])
        with self.assertRaises(ValidationError):
            save_parcel(actor=self.owner, parcel=parcel, expected_version=1, data={}, uploads=[self.image()])
        other = save_parcel(actor=self.owner, data=self.data(tracking_no="OTHR"), uploads=[self.image()])
        with self.assertRaises(ValidationError):
            save_parcel(actor=self.owner, parcel=parcel, expected_version=1, data={}, remove_photo_ids=[other.photos.get().pk])
        parcel.refresh_from_db()
        self.assertEqual(parcel.version, 1)
        self.assertEqual(parcel.photos.active().count(), 5)

    def test_database_failure_rolls_back_metadata_audit_and_new_files(self):
        with patch("records.services._audit", side_effect=RuntimeError("simulated audit failure")), self.assertRaises(RuntimeError):
            self.parcel(uploads=[self.image()])
        self.assertFalse(Parcel.objects.exists())
        self.assertFalse(Photo.objects.exists())
        self.assertFalse(AuditLog.objects.exists())
        self.assertEqual(list(Path(self.temp.name).rglob("*.jpg")), [])

    def test_private_photo_path_rejects_traversal_absolute_and_symlink(self):
        for name in ("../secrets", "/etc/passwd", "", ".", "a/../../outside"):
            with self.subTest(name=name), self.assertRaises(ValidationError):
                safe_photo_path(name)
        with tempfile.TemporaryDirectory() as outside:
            Path(self.temp.name, "escape").symlink_to(outside, target_is_directory=True)
            with self.assertRaises(ValidationError):
                safe_photo_path("escape/secret.jpg")
