import hashlib
from datetime import timedelta
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User, OTPVerification


@override_settings(DEBUG=True, OTP_DEBUG_SHOW_CODE=True)
class RegistrationOTPTests(APITestCase):
    phone = "09120000011"
    password = "Strong-Registration-Password-2026!"

    def request_otp(self, phone=None):
        return self.client.post(
            "/api/v1/auth/otp/request/",
            {
                "phone": phone or self.phone,
                "purpose": "registration",
            },
            format="json",
        )

    def register(self, code, phone=None):
        return self.client.post(
            "/api/v1/auth/register/",
            {
                "phone": phone or self.phone,
                "first_name": "Test",
                "last_name": "Customer",
                "password": self.password,
                "code": code,
            },
            format="json",
        )

    def test_registration_otp_is_hashed_and_debug_code_is_returned(self):
        response = self.request_otp()

        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertIn("debug_code", response.data)

        code = response.data["debug_code"]
        otp = OTPVerification.objects.get(
            phone=self.phone,
            purpose=OTPVerification.Purpose.REGISTRATION,
        )
        self.assertEqual(
            otp.code_hash,
            hashlib.sha256(code.encode()).hexdigest(),
        )
        self.assertNotEqual(otp.code_hash, code)

    def test_registration_otp_rejects_already_registered_phone(self):
        User.objects.create_user(phone=self.phone, password=self.password)

        response = self.request_otp()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(
            OTPVerification.objects.filter(phone=self.phone).exists()
        )

    def test_registration_otp_rate_limit_after_three_requests(self):
        for _ in range(3):
            response = self.request_otp()
            self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)

        response = self.request_otp()

        self.assertEqual(response.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertEqual(
            OTPVerification.objects.filter(
                phone=self.phone,
                purpose=OTPVerification.Purpose.REGISTRATION,
            ).count(),
            3,
        )

    def test_successful_registration_verifies_phone_and_consumes_otp(self):
        otp_response = self.request_otp()
        code = otp_response.data["debug_code"]

        response = self.register(code)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(phone=self.phone)
        self.assertTrue(user.phone_verified)

        otp = OTPVerification.objects.get(phone=self.phone)
        self.assertIsNotNone(otp.consumed_at)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    def test_registration_rejects_wrong_code_and_increments_attempts(self):
        self.request_otp()

        response = self.register("000000")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        otp = OTPVerification.objects.get(phone=self.phone)
        self.assertEqual(otp.attempts, 1)
        self.assertFalse(User.objects.filter(phone=self.phone).exists())

    def test_registration_rejects_expired_otp(self):
        self.request_otp()
        otp = OTPVerification.objects.get(phone=self.phone)
        otp.expires_at = timezone.now() - timedelta(seconds=1)
        otp.save(update_fields=["expires_at"])

        response = self.register("123456")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(User.objects.filter(phone=self.phone).exists())

    def test_registration_rejects_otp_after_five_failed_attempts(self):
        self.request_otp()
        otp = OTPVerification.objects.get(phone=self.phone)
        otp.attempts = 5
        otp.save(update_fields=["attempts"])

        response = self.register("123456")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        otp.refresh_from_db()
        self.assertEqual(otp.attempts, 6)
        self.assertFalse(User.objects.filter(phone=self.phone).exists())

    def test_registration_otp_cannot_be_reused(self):
        otp_response = self.request_otp()
        code = otp_response.data["debug_code"]

        first_response = self.register(code)
        second_response = self.register(code)

        self.assertEqual(first_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(User.objects.filter(phone=self.phone).count(), 1)

    def test_registration_does_not_accept_password_reset_otp(self):
        code = "482951"
        OTPVerification.objects.create(
            phone=self.phone,
            purpose=OTPVerification.Purpose.PASSWORD_RESET,
            code_hash=hashlib.sha256(code.encode()).hexdigest(),
            expires_at=timezone.now() + timedelta(minutes=5),
        )

        response = self.register(code)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(User.objects.filter(phone=self.phone).exists())

    @override_settings(OTP_DEBUG_SHOW_CODE=False)
    def test_debug_code_is_hidden_when_setting_is_disabled(self):
        response = self.request_otp()

        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertNotIn("debug_code", response.data)
        self.assertTrue(OTPVerification.objects.filter(phone=self.phone).exists())

    @override_settings(DEBUG=False)
    def test_otp_request_returns_503_when_sms_is_not_configured(self):
        response = self.request_otp()

        self.assertEqual(
            response.status_code,
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )
        self.assertFalse(
            OTPVerification.objects.filter(phone=self.phone).exists()
        )
