import requests
from unittest.mock import patch

from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User


GOOGLE_CLAIMS = {
    "sub": "google-test-sub-001",
    "email": "google.customer@example.com",
    "email_verified": True,
    "given_name": "Google",
    "family_name": "Customer",
}


@override_settings(GOOGLE_CLIENT_ID="test-google-client-id")
class GoogleSignInTests(APITestCase):
    @patch("apps.accounts.views.id_token.verify_oauth2_token", side_effect=ValueError("invalid token"))
    def test_invalid_google_token_is_rejected(self, verify_token):
        response = self.client.post(
            self.url,
            {"credential": "invalid-credential"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(User.objects.count(), 0)

    @patch(
        "apps.accounts.views.id_token.verify_oauth2_token",
        side_effect=requests.exceptions.ConnectionError("Google unavailable"),
    )
    def test_google_network_error_returns_service_unavailable(self, verify_token):
        response = self.client.post(
            self.url,
            {"credential": "fake-google-credential"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(User.objects.count(), 0)
    def setUp(self):
        self.url = "/api/v1/auth/google/"

    @patch("apps.accounts.views.id_token.verify_oauth2_token", return_value=GOOGLE_CLAIMS)
    def test_new_google_customer_is_created(self, verify_token):
        response = self.client.post(
            self.url,
            {"credential": "fake-google-credential"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(User.objects.filter(google_sub=GOOGLE_CLAIMS["sub"]).exists())
        user = User.objects.get(google_sub=GOOGLE_CLAIMS["sub"])
        self.assertEqual(user.email, GOOGLE_CLAIMS["email"])
        self.assertTrue(user.email_verified)
        self.assertEqual(user.role, User.Role.CUSTOMER)
        self.assertIsNone(user.phone)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    @patch("apps.accounts.views.id_token.verify_oauth2_token", return_value=GOOGLE_CLAIMS)
    def test_existing_google_customer_can_sign_in(self, verify_token):
        user = User.objects.create_user(
            phone=None,
            password=None,
            email=GOOGLE_CLAIMS["email"],
            google_sub=GOOGLE_CLAIMS["sub"],
            email_verified=True,
        )

        response = self.client.post(
            self.url,
            {"credential": "fake-google-credential"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(User.objects.filter(google_sub=GOOGLE_CLAIMS["sub"]).count(), 1)
        self.assertEqual(response.data["user"]["id"], user.id)

    @patch("apps.accounts.views.id_token.verify_oauth2_token", return_value=GOOGLE_CLAIMS)
    def test_inactive_google_customer_cannot_sign_in(self, verify_token):
        User.objects.create_user(
            phone=None,
            password=None,
            email=GOOGLE_CLAIMS["email"],
            google_sub=GOOGLE_CLAIMS["sub"],
            email_verified=True,
            is_active=False,
        )

        response = self.client.post(
            self.url,
            {"credential": "fake-google-credential"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertNotIn("access", response.data)
        self.assertNotIn("refresh", response.data)
    @patch("apps.accounts.views.id_token.verify_oauth2_token", return_value=GOOGLE_CLAIMS)
    def test_existing_email_requires_account_linking(self, verify_token):
        existing = User.objects.create_user(
            phone="09120000001",
            password="StrongPassword123!",
            email=GOOGLE_CLAIMS["email"],
        )

        response = self.client.post(
            self.url,
            {"credential": "fake-google-credential"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(response.data["code"], "google_account_link_required")
        self.assertEqual(User.objects.count(), 1)
        existing.refresh_from_db()
        self.assertFalse(existing.google_sub)

    @patch(
        "apps.accounts.views.id_token.verify_oauth2_token",
        return_value={**GOOGLE_CLAIMS, "email_verified": False},
    )
    def test_unverified_google_email_is_rejected(self, verify_token):
        response = self.client.post(
            self.url,
            {"credential": "fake-google-credential"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(User.objects.count(), 0)

    @patch("apps.accounts.views.id_token.verify_oauth2_token", return_value=GOOGLE_CLAIMS)
    def test_google_signin_throttle_returns_429(self, verify_token):
        from django.core.cache import cache
        cache.clear()
        with patch("rest_framework.throttling.ScopedRateThrottle.get_rate", return_value="2/minute"):
            first = self.client.post(self.url, {"credential": "fake-credential"}, format="json")
            second = self.client.post(self.url, {"credential": "fake-credential"}, format="json")
            third = self.client.post(self.url, {"credential": "fake-credential"}, format="json")

        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(third.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
    @patch("apps.accounts.views.id_token.verify_oauth2_token", return_value=GOOGLE_CLAIMS)
    def test_staff_google_sign_in_is_rejected(self, verify_token):
        User.objects.create_user(
            phone="09120000002",
            password="StrongPassword123!",
            email=GOOGLE_CLAIMS["email"],
            google_sub=GOOGLE_CLAIMS["sub"],
            role=User.Role.BARBER,
        )

        response = self.client.post(
            self.url,
            {"credential": "fake-google-credential"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


@override_settings(GOOGLE_CLIENT_ID="test-google-client-id")
class GoogleAccountLinkTests(APITestCase):
    def setUp(self):
        self.url = "/api/v1/auth/google/link/"
        self.user = User.objects.create_user(
            phone="09120000003",
            password="StrongPassword123!",
        )

    @patch("apps.accounts.views.id_token.verify_oauth2_token", return_value=GOOGLE_CLAIMS)
    def test_unauthenticated_link_is_rejected(self, verify_token):
        response = self.client.post(
            self.url,
            {"credential": "fake-google-credential"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.user.refresh_from_db()
        self.assertFalse(self.user.google_sub)

    @patch("apps.accounts.views.id_token.verify_oauth2_token", return_value=GOOGLE_CLAIMS)
    def test_customer_can_link_google_account(self, verify_token):
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            self.url,
            {"credential": "fake-google-credential"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertEqual(self.user.google_sub, GOOGLE_CLAIMS["sub"])
        self.assertEqual(self.user.email, GOOGLE_CLAIMS["email"])
        self.assertTrue(self.user.email_verified)

    @patch("apps.accounts.views.id_token.verify_oauth2_token", return_value=GOOGLE_CLAIMS)
    def test_different_existing_email_is_not_overwritten(self, verify_token):
        self.user.email = "old.email@example.com"
        self.user.save(update_fields=["email"])
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            self.url,
            {"credential": "fake-google-credential"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "old.email@example.com")
        self.assertFalse(self.user.google_sub)

    @patch("apps.accounts.views.id_token.verify_oauth2_token", return_value=GOOGLE_CLAIMS)
    def test_google_account_already_linked_elsewhere_is_rejected(self, verify_token):
        User.objects.create_user(
            phone=None,
            password=None,
            email=GOOGLE_CLAIMS["email"],
            google_sub=GOOGLE_CLAIMS["sub"],
        )
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            self.url,
            {"credential": "fake-google-credential"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.user.refresh_from_db()
        self.assertFalse(self.user.google_sub)
    @patch("apps.accounts.views.id_token.verify_oauth2_token", return_value=GOOGLE_CLAIMS)
    def test_inactive_customer_cannot_link_google_account(self, verify_token):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            self.url,
            {"credential": "fake-google-credential"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.user.refresh_from_db()
        self.assertFalse(self.user.google_sub)
        self.assertFalse(self.user.email)
