import hashlib
from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User, OTPVerification
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken


class PhoneChangeTests(APITestCase):
    code = "482951"
    old_phone = "09120000001"
    new_phone = "09120000002"

    def setUp(self):
        self.user = User.objects.create_user(
            phone=self.old_phone,
            password="Strong-Password-2026!",
        )

    def create_otp(self, user=None, phone=None, code=None, expires=None):
        code = code or self.code
        return OTPVerification.objects.create(
            phone=phone or self.new_phone,
            purpose=OTPVerification.Purpose.PHONE_CHANGE,
            user=user or self.user,
            code_hash=hashlib.sha256(code.encode()).hexdigest(),
            expires_at=expires or timezone.now() + timedelta(minutes=5),
        )

    def post_change(self, phone=None, code=None):
        self.client.force_authenticate(user=self.user)
        return self.client.post(
            "/api/v1/auth/phone/change/",
            {"phone": phone or self.new_phone, "code": code or self.code},
            format="json",
        )

    def test_unauthenticated_user_cannot_change_phone(self):
        response = self.client.post(
            "/api/v1/auth/phone/change/",
            {"phone": self.new_phone, "code": self.code},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_successful_phone_change_verifies_phone_and_revokes_tokens(self):
        otp = self.create_otp()
        old_tokens = [
            str(RefreshToken.for_user(self.user))
            for _ in range(2)
        ]

        response = self.post_change()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        otp.refresh_from_db()
        self.assertEqual(self.user.phone, self.new_phone)
        self.assertTrue(self.user.phone_verified)
        self.assertIsNotNone(otp.consumed_at)
        self.assertEqual(
            BlacklistedToken.objects.filter(token__user=self.user).count(),
            2,
        )
        for token in old_tokens:
            with self.assertRaises(Exception):
                RefreshToken(token).check_blacklist()

    def test_wrong_code_does_not_change_phone_and_increments_attempts(self):
        otp = self.create_otp()

        response = self.post_change(code="111111")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.user.refresh_from_db()
        otp.refresh_from_db()
        self.assertEqual(self.user.phone, self.old_phone)
        self.assertEqual(otp.attempts, 1)
        self.assertIsNone(otp.consumed_at)

    def test_expired_code_is_rejected(self):
        otp = self.create_otp(
            expires=timezone.now() - timedelta(seconds=1)
        )

        response = self.post_change()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.user.refresh_from_db()
        self.assertEqual(self.user.phone, self.old_phone)

    def test_otp_bound_to_another_user_is_rejected(self):
        other_user = User.objects.create_user(
            phone="09120000003",
            password="Another-Strong-Password-2026!",
        )
        self.create_otp(user=other_user)

        response = self.post_change()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.user.refresh_from_db()
        self.assertEqual(self.user.phone, self.old_phone)

    def test_consumed_otp_cannot_be_reused(self):
        otp = self.create_otp()
        self.assertEqual(self.post_change().status_code, status.HTTP_200_OK)

        self.user.phone = self.old_phone
        self.user.save(update_fields=["phone"])
        response = self.post_change()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.user.refresh_from_db()
        self.assertEqual(self.user.phone, self.old_phone)
        otp.refresh_from_db()
        self.assertIsNotNone(otp.consumed_at)

    def test_phone_already_used_by_another_user_is_rejected(self):
        User.objects.create_user(
            phone=self.new_phone,
            password="Another-Strong-Password-2026!",
        )
        self.create_otp()

        response = self.post_change()

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.user.refresh_from_db()
        self.assertEqual(self.user.phone, self.old_phone)
