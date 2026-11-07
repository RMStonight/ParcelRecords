import io
from unittest.mock import patch

from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from records.models import AuditLog, Parcel, User, normalize_tracking_no


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ModelInvariantTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owner", display_name="记录人", password="Initial!Pass604", must_change_password=False)

    def parcel(self, **changes):
        values = dict(owner=self.owner, direction="in", tracking_no="0123", carrier="顺丰")
        values.update(changes)
        return Parcel.objects.create(**values)

    def test_normalize_scanner_whitespace_and_ascii_case(self):
        self.assertEqual(normalize_tracking_no(" sf\t 123\n\u3000ab "), "SF123AB")

    def test_database_permits_only_one_developer(self):
        User.objects.create(username="developer1", display_name="开发者", role="developer")
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create(username="developer2", display_name="开发者二", role="developer")

    def test_database_allows_duplicate_suffix_without_merging_records(self):
        original = self.parcel()
        duplicate = self.parcel()
        self.assertNotEqual(original.pk, duplicate.pk)
        self.parcel(direction="out")
        original.deleted_at = timezone.now()
        original.save(update_fields=["deleted_at"])
        replacement = self.parcel()
        self.assertIn(replacement, Parcel.objects.active())
        self.assertNotIn(original, Parcel.objects.active())

    def test_database_rejects_invalid_roles_and_versions(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create(username="badrole", display_name="无效", role="root")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.parcel(version=0)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class BootstrapTests(TestCase):
    def test_interactive_bootstrap_hashes_password_and_is_idempotent(self):
        password = "Initial!Pass604"
        output = io.StringIO()
        with patch("records.management.commands.bootstrap_developer.getpass", side_effect=[password, password]) as prompt:
            call_command("bootstrap_developer", username="developer", display_name="开发者", stdout=output)
        self.assertEqual(prompt.call_count, 2)
        user = User.objects.get(role="developer")
        self.assertTrue(user.check_password(password))
        self.assertFalse(user.must_change_password)
        self.assertFalse(user.is_superuser)
        self.assertEqual(AuditLog.objects.filter(action="user.bootstrap").count(), 1)
        original_hash = user.password
        with patch("records.management.commands.bootstrap_developer.getpass", side_effect=AssertionError("must not prompt")):
            call_command("bootstrap_developer", username="changed", display_name="不应改变", stdout=output)
        user.refresh_from_db()
        self.assertEqual(user.username, "developer")
        self.assertEqual(user.password, original_hash)
        self.assertEqual(User.objects.filter(role="developer").count(), 1)
