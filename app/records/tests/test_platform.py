from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from parcel_project.middleware import LoginThrottleMiddleware


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PlatformBoundaryTests(TestCase):
    def setUp(self):
        LoginThrottleMiddleware.clear()
        self.addCleanup(LoginThrottleMiddleware.clear)
        self.user = get_user_model().objects.create_user(
            username='platform-user', display_name='测试成员',
            password='Correct-platform-pass-2026', must_change_password=False,
        )

    def test_request_cap_rejects_before_any_business_change(self):
        self.client.force_login(self.user)
        response = self.client.generic(
            'POST', '/records/new/', b'x',
            content_type='application/x-www-form-urlencoded',
            CONTENT_LENGTH=str(31 * 1024 * 1024),
        )
        self.assertEqual(response.status_code, 413)
        self.assertEqual(self.user.parcels.count(), 0)

    def test_repeated_login_failures_are_bounded(self):
        for _ in range(10):
            self.client.post('/login/', {'username': self.user.username, 'password': 'incorrect'})
        response = self.client.post('/login/', {'username': self.user.username, 'password': 'Correct-platform-pass-2026'})
        self.assertEqual(response.status_code, 429)
        self.assertIn('Retry-After', response.headers)

    def test_existing_session_cannot_clear_other_login_failure_bucket(self):
        another = get_user_model().objects.create_user(
            username='another-platform-user', display_name='另一成员',
            password='Another-correct-pass-2026', must_change_password=False,
        )
        existing_session = Client()
        existing_session.force_login(another)
        for _ in range(9):
            self.client.post('/login/', {'username': self.user.username, 'password': 'incorrect'})
        existing_session.post('/login/', {'username': self.user.username, 'password': 'incorrect'})
        self.client.post('/login/', {'username': self.user.username, 'password': 'incorrect'})
        blocked = self.client.post('/login/', {'username': self.user.username, 'password': 'Correct-platform-pass-2026'})
        self.assertEqual(blocked.status_code, 429)

    def test_private_responses_and_csp(self):
        self.client.force_login(self.user)
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response.headers['Cache-Control'])
        self.assertIn("frame-ancestors 'none'", response.headers['Content-Security-Policy'])
        self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')

    def test_role_and_password_gate_apply_on_next_request(self):
        self.client.force_login(self.user)
        get_user_model().objects.filter(pk=self.user.pk).update(must_change_password=True)
        response = self.client.get('/')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, '/password/')
        get_user_model().objects.filter(pk=self.user.pk).update(is_active=False)
        response = self.client.get('/')
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith('/login/'))
