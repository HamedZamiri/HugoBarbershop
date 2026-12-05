from datetime import timedelta

from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User


class PhonePasswordLoginTests(APITestCase):
    url = "/api/v1/auth/login/"
    password = "Strong-Test-Password-2026!"

    def setUp(self):
        self.users = {}
        roles = [
            User.Role.CUSTOMER,
            User.Role.BARBER,
            User.Role.MANAGER,
        ]
        for index, role in enumerate(roles, start=1):
            self.users[role] = User.objects.create_user(
                phone=f"091200000{index:02d}",
                password=self.password,
                role=role,
            )

    def test_successful_login_returns_tokens_and_user(self):
        user = self.users[User.Role.CUSTOMER]
        response = self.client.post(
            self.url,
            {"phone": user.phone, "password": self.password},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        self.assertEqual(response.data["user"]["id"], user.id)

    def test_unknown_phone_and_wrong_password_use_same_generic_status(self):
        unknown = self.client.post(
            self.url,
            {"phone": "09129999999", "password": self.password},
            format="json",
        )
        wrong = self.client.post(
            self.url,
            {"phone": self.users[User.Role.CUSTOMER].phone, "password": "Wrong-Password-2026!"},
            format="json",
        )
        self.assertEqual(unknown.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(wrong.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(unknown.data["detail"], wrong.data["detail"])

    def test_wrong_password_returns_401(self):
        user = self.users[User.Role.CUSTOMER]
        response = self.client.post(
            self.url,
            {"phone": user.phone, "password": "Wrong-Password-2026!"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_customer_cookie_session_hides_refresh_token_from_json(self):
        user = self.users[User.Role.CUSTOMER]
        response = self.client.post(
            self.url,
            {"phone": user.phone, "password": self.password, "session_cookie": True},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertNotIn("refresh", response.data)
        cookie = response.cookies.get("hugo_customer_refresh")
        self.assertIsNotNone(cookie)
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Strict")

    def test_customer_cookie_refresh_and_logout(self):
        user = self.users[User.Role.CUSTOMER]
        login = self.client.post(self.url, {"phone": user.phone, "password": self.password, "session_cookie": True}, format="json")
        self.client.cookies["hugo_customer_refresh"] = login.cookies["hugo_customer_refresh"].value
        refreshed = self.client.post("/api/v1/auth/customer/refresh/", {}, format="json", HTTP_ORIGIN="http://127.0.0.1:5500")
        self.assertEqual(refreshed.status_code, status.HTTP_200_OK)
        self.assertIn("access", refreshed.data)
        logout = self.client.post("/api/v1/auth/customer/logout/", {}, format="json", HTTP_ORIGIN="http://127.0.0.1:5500")
        self.assertEqual(logout.status_code, status.HTTP_200_OK)
        denied = self.client.post("/api/v1/auth/customer/refresh/", {}, format="json", HTTP_ORIGIN="http://127.0.0.1:5500")
        self.assertEqual(denied.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_customer_refresh_rejects_untrusted_origin(self):
        user = self.users[User.Role.CUSTOMER]
        login = self.client.post(self.url, {"phone": user.phone, "password": self.password, "session_cookie": True}, format="json")
        self.client.cookies["hugo_customer_refresh"] = login.cookies["hugo_customer_refresh"].value
        response = self.client.post("/api/v1/auth/customer/refresh/", {}, format="json", HTTP_ORIGIN="https://attacker.example")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_staff_login_keeps_legacy_json_refresh_contract(self):
        user = self.users[User.Role.BARBER]
        response = self.client.post(self.url, {"phone": user.phone, "password": self.password}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("refresh", response.data)
        self.assertNotIn("hugo_customer_refresh", response.cookies)

    def test_staff_cannot_start_customer_cookie_session(self):
        user = self.users[User.Role.BARBER]
        response = self.client.post(self.url, {"phone": user.phone, "password": self.password, "session_cookie": True}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertNotIn("access", response.data)

    def test_inactive_account_returns_401(self):
        user = self.users[User.Role.CUSTOMER]
        user.is_active = False
        user.save(update_fields=["is_active"])

        response = self.client.post(
            self.url,
            {"phone": user.phone, "password": self.password},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_remember_me_lifetimes_for_all_roles(self):
        expected = {
            User.Role.CUSTOMER: (timedelta(days=1), timedelta(days=7)),
            User.Role.BARBER: (timedelta(hours=8), timedelta(days=1)),
            User.Role.MANAGER: (timedelta(hours=4), timedelta(hours=12)),
        }

        for role, user in self.users.items():
            short_lifetime, long_lifetime = expected[role]

            for remember_me, lifetime in (
                (False, short_lifetime),
                (True, long_lifetime),
            ):
                with self.subTest(role=role, remember_me=remember_me):
                    response = self.client.post(
                        self.url,
                        {
                            "phone": user.phone,
                            "password": self.password,
                            "remember_me": remember_me,
                        },
                        format="json",
                    )
                    self.assertEqual(response.status_code, status.HTTP_200_OK)

                    refresh = RefreshToken(response.data["refresh"])
                    actual_lifetime = timedelta(
                        seconds=refresh["exp"] - refresh["iat"]
                    )
                    self.assertEqual(actual_lifetime, lifetime)