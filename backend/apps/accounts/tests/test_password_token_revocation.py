import hashlib
from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User, OTPVerification
from rest_framework_simplejwt.token_blacklist.models import (
    OutstandingToken,
    BlacklistedToken,
)


class PasswordTokenRevocationTests(APITestCase):
    password = "Strong-Old-Password-2026!"
    new_password = "Strong-New-Password-2026!"
    phone = "09120000001"

    def setUp(self):
        self.user = User.objects.create_user(
            phone=self.phone,
            password=self.password,
        )

    def create_refresh_tokens(self, count=2):
        return [
            str(RefreshToken.for_user(self.user))
            for _ in range(count)
        ]

    def assert_all_refresh_tokens_blacklisted(self):
        outstanding = OutstandingToken.objects.filter(user=self.user)
        self.assertGreaterEqual(outstanding.count(), 2)
        self.assertEqual(
            BlacklistedToken.objects.filter(token__user=self.user).count(),
            outstanding.count(),
        )

    def test_change_password_revokes_all_refresh_tokens(self):
        old_tokens = self.create_refresh_tokens()

        self.client.force_authenticate(user=self.user)
        response = self.client.post(
            "/api/v1/auth/password/change/",
            {
                "current_password": self.password,
                "new_password": self.new_password,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.new_password))
        self.assert_all_refresh_tokens_blacklisted()

        for token in old_tokens:
            with self.assertRaises(Exception):
                RefreshToken(token).check_blacklist()

    def test_password_reset_revokes_tokens_and_consumes_otp(self):
        old_tokens = self.create_refresh_tokens()
        code = "482951"
        otp = OTPVerification.objects.create(
            phone=self.phone,
            purpose=OTPVerification.Purpose.PASSWORD_RESET,
            code_hash=hashlib.sha256(code.encode()).hexdigest(),
            expires_at=timezone.now() + timedelta(minutes=5),
        )

        response = self.client.post(
            "/api/v1/auth/password/reset/",
            {
                "phone": self.phone,
                "code": code,
                "new_password": self.new_password,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        otp.refresh_from_db()
        self.assertTrue(self.user.check_password(self.new_password))
        self.assertIsNotNone(otp.consumed_at)
        self.assert_all_refresh_tokens_blacklisted()

        for token in old_tokens:
            with self.assertRaises(Exception):
                RefreshToken(token).check_blacklist()