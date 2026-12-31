import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from utils.email_sender import send_password_reset_otp_email

from .models import PasswordResetOTP

User = get_user_model()


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    EMAIL_HOST_USER='test@example.com',
    DEFAULT_FROM_EMAIL='EcoConnect <test@example.com>',
)
class UserApiTests(APITestCase):
    register_url = '/api/auth/register/'
    login_url = '/api/auth/login/'
    refresh_url = '/api/auth/refresh/'
    me_url = '/api/auth/me/'
    forgot_url = '/api/auth/forgot-password/'
    verify_url = '/api/auth/verify-otp/'
    reset_url = '/api/auth/reset-password/'
    old_password = 'strong-pass-123'
    new_password = 'brand-new-pass-456'

    def setUp(self):
        cache.clear()
        mail.outbox = []

    def register_user(self, email='student@example.com', password=None):
        return self.client.post(
            self.register_url,
            {
                'first_name': 'Eco Student',
                'email': email,
                'password': password or self.old_password,
                'phone': '9800000000',
                'location': 'Kathmandu',
            },
            format='json',
        )

    def login_user(self, email='student@example.com', password=None):
        return self.client.post(
            self.login_url,
            {
                'email': email,
                'password': password or self.old_password,
            },
            format='json',
        )

    def authenticate(self, response):
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {response.data['access']}"
        )

    def request_otp(self, email='student@example.com'):
        response = self.client.post(
            self.forgot_url, {'email': email}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(mail.outbox), 1)
        match = re.search(r'\b(\d{6})\b', mail.outbox[-1].body)
        self.assertIsNotNone(match)
        return match.group(1)

    # Registration

    def test_register_with_email(self):
        response = self.register_user(email='Student@Example.COM')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(User.objects.count(), 1)
        user = User.objects.get()
        self.assertEqual(user.email, 'student@example.com')
        self.assertEqual(user.username, 'student@example.com')
        self.assertEqual(user.first_name, 'Eco Student')
        self.assertEqual(user.profile.phone, '9800000000')

    def test_register_requires_email(self):
        response = self.client.post(
            self.register_url,
            {'first_name': 'No Email', 'password': self.old_password},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('email', response.data)

    def test_duplicate_email_rejected_case_insensitive(self):
        self.register_user(email='student@example.com')
        response = self.register_user(email='STUDENT@example.com')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('email', response.data)

    # Login

    def test_login_with_email(self):
        self.register_user()
        response = self.login_user(email='STUDENT@EXAMPLE.COM')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)

    def test_login_wrong_password_generic_error(self):
        self.register_user()
        response = self.login_user(password='wrong-password')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(str(response.data['detail']), 'Invalid email or password')

    def test_login_wrong_email_same_generic_error(self):
        self.register_user()
        wrong_password = self.login_user(password='wrong-password')
        unknown_email = self.login_user(email='nobody@example.com')
        self.assertEqual(unknown_email.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(
            str(unknown_email.data['detail']), 'Invalid email or password'
        )
        self.assertEqual(
            str(unknown_email.data['detail']), str(wrong_password.data['detail'])
        )

    def test_me_and_patch_me(self):
        self.register_user()
        login = self.login_user()
        self.authenticate(login)
        response = self.client.get(self.me_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['email'], 'student@example.com')
        self.assertEqual(response.data['phone'], '9800000000')
        self.assertEqual(response.data['location'], 'Kathmandu')
        self.assertEqual(response.data['role'], 'user')

        response = self.client.patch(
            self.me_url,
            {
                'first_name': 'Updated Name',
                'phone': '9811111111',
                'location': 'Pokhara',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['first_name'], 'Updated Name')
        self.assertEqual(response.data['phone'], '9811111111')
        self.assertEqual(response.data['location'], 'Pokhara')

    def test_refresh(self):
        self.register_user()
        login = self.login_user()
        response = self.client.post(
            self.refresh_url,
            {'refresh': login.data['refresh']},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)

    def test_set_user_email_command_fixes_legacy_user(self):
        User.objects.create_user(
            username='samyog', email='', password=self.old_password
        )
        call_command('set_user_email', 'samyog', 'Samyog@Example.com')
        user = User.objects.get(username='samyog')
        self.assertEqual(user.email, 'samyog@example.com')
        response = self.login_user(
            email='samyog@example.com', password=self.old_password
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    # Forgot password / OTP

    def test_password_reset_email_has_escaped_html_and_plain_text(self):
        name = 'A&B <Admin>'
        otp = '<123&>'
        user = User(first_name=name, email='student@example.com')

        send_password_reset_otp_email(user, otp)

        message = mail.outbox[-1]
        self.assertIn(f'Hi {name}', message.body)
        self.assertIn(otp, message.body)
        self.assertEqual(len(message.alternatives), 1)
        html_body, content_type = message.alternatives[0]
        self.assertEqual(content_type, 'text/html')
        self.assertIn('EcoConnect', html_body)
        self.assertIn('A&amp;B &lt;Admin&gt;', html_body)
        self.assertIn('&lt;123&amp;&gt;', html_body)
        self.assertNotIn(name, html_body)
        self.assertNotIn(otp, html_body)

    def test_forgot_password_same_response_existing_and_unknown(self):
        self.register_user()
        existing = self.client.post(
            self.forgot_url, {'email': 'student@example.com'}, format='json'
        )
        self.assertEqual(existing.status_code, status.HTTP_200_OK)
        self.assertTrue(existing.data['success'])
        self.assertEqual(
            existing.data['message'],
            'If your email is registered, a verification code has been sent.',
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].subject, 'EcoConnect password reset code'
        )
        self.assertEqual(mail.outbox[0].to, ['student@example.com'])

        unknown = self.client.post(
            self.forgot_url, {'email': 'nobody@example.com'}, format='json'
        )
        self.assertEqual(unknown.status_code, status.HTTP_200_OK)
        self.assertEqual(unknown.data, existing.data)
        self.assertEqual(len(mail.outbox), 1)

    def test_otp_is_hashed_and_old_otps_invalidated(self):
        self.register_user()
        first_otp = self.request_otp()
        first = PasswordResetOTP.objects.get()
        self.assertNotEqual(first.otp_hash, first_otp)
        self.assertTrue(first.otp_hash.startswith(('pbkdf2_', 'argon2', 'scrypt', 'bcrypt')))

        cache.clear()  # bypass resend cooldown for this test
        second_otp = self.request_otp()
        first.refresh_from_db()
        second = PasswordResetOTP.objects.order_by('-created_at').first()
        self.assertTrue(first.is_used)
        self.assertFalse(second.is_used)
        self.assertNotEqual(second.otp_hash, second_otp)

    def test_forgot_password_resend_cooldown(self):
        self.register_user()
        first = self.client.post(
            self.forgot_url, {'email': 'student@example.com'}, format='json'
        )
        second = self.client.post(
            self.forgot_url, {'email': 'student@example.com'}, format='json'
        )
        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(second.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertFalse(second.data['success'])
        self.assertIn('wait', str(second.data['message']).lower())

    def test_verify_otp_works_once_and_reset_changes_password(self):
        self.register_user()
        otp = self.request_otp()
        verify = self.client.post(
            self.verify_url,
            {'email': 'student@example.com', 'otp': otp},
            format='json',
        )
        self.assertEqual(verify.status_code, status.HTTP_200_OK)
        reset_token = verify.data['reset_token']

        reset = self.client.post(
            self.reset_url,
            {
                'email': 'student@example.com',
                'reset_token': reset_token,
                'password': self.new_password,
                'confirm_password': self.new_password,
            },
            format='json',
        )
        self.assertEqual(reset.status_code, status.HTTP_200_OK)
        self.assertTrue(reset.data['success'])

        old_login = self.login_user(password=self.old_password)
        self.assertEqual(old_login.status_code, status.HTTP_401_UNAUTHORIZED)
        new_login = self.login_user(password=self.new_password)
        self.assertEqual(new_login.status_code, status.HTTP_200_OK)

        # The OTP and reset token cannot be reused after a successful reset.
        reuse_verify = self.client.post(
            self.verify_url,
            {'email': 'student@example.com', 'otp': otp},
            format='json',
        )
        self.assertEqual(reuse_verify.status_code, status.HTTP_400_BAD_REQUEST)
        reuse_reset = self.client.post(
            self.reset_url,
            {
                'email': 'student@example.com',
                'reset_token': reset_token,
                'password': 'another-pass-789',
                'confirm_password': 'another-pass-789',
            },
            format='json',
        )
        self.assertEqual(reuse_reset.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(reuse_verify.data['success'])
        self.assertFalse(reuse_reset.data['success'])

    def test_expired_otp_fails(self):
        self.register_user()
        otp = self.request_otp()
        PasswordResetOTP.objects.update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        response = self.client.post(
            self.verify_url,
            {'email': 'student@example.com', 'otp': otp},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['code'], 'otp_expired')

    def test_five_wrong_attempts_lock_otp(self):
        self.register_user()
        otp = self.request_otp()
        wrong_otp = '000000' if otp != '000000' else '111111'

        for expected_left in (4, 3, 2, 1):
            response = self.client.post(
                self.verify_url,
                {'email': 'student@example.com', 'otp': wrong_otp},
                format='json',
            )
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertEqual(response.data['attempts_left'], expected_left)

        fifth = self.client.post(
            self.verify_url,
            {'email': 'student@example.com', 'otp': wrong_otp},
            format='json',
        )
        self.assertEqual(fifth.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(fifth.data['code'], 'otp_invalid')
        self.assertEqual(fifth.data['attempts_left'], 0)

        otp_obj = PasswordResetOTP.objects.get()
        self.assertEqual(otp_obj.attempts, 5)

        # Even the correct OTP is rejected now. Clear cache to avoid throttle.
        cache.clear()
        locked = self.client.post(
            self.verify_url,
            {'email': 'student@example.com', 'otp': otp},
            format='json',
        )
        self.assertEqual(
            locked.status_code, status.HTTP_429_TOO_MANY_REQUESTS
        )
        self.assertEqual(locked.data['code'], 'otp_locked')
        self.assertFalse(locked.data['success'])

    def test_reset_password_validates_match_and_strength(self):
        self.register_user()
        otp = self.request_otp()
        verify = self.client.post(
            self.verify_url,
            {'email': 'student@example.com', 'otp': otp},
            format='json',
        )
        token = verify.data['reset_token']

        mismatch = self.client.post(
            self.reset_url,
            {
                'email': 'student@example.com',
                'reset_token': token,
                'password': self.new_password,
                'confirm_password': 'different-pass-456',
            },
            format='json',
        )
        self.assertEqual(mismatch.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(mismatch.data['success'])

        weak = self.client.post(
            self.reset_url,
            {
                'email': 'student@example.com',
                'reset_token': token,
                'password': '123',
                'confirm_password': '123',
            },
            format='json',
        )
        self.assertEqual(weak.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('errors', weak.data)
        self.assertFalse(weak.data['success'])

        invalid_token = self.client.post(
            self.reset_url,
            {
                'email': 'student@example.com',
                'reset_token': 'not-a-valid-token',
                'password': self.new_password,
                'confirm_password': self.new_password,
            },
            format='json',
        )
        self.assertEqual(invalid_token.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(invalid_token.data['success'])
