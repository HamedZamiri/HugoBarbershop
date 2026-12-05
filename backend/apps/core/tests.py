from cryptography.fernet import Fernet
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.core.models import AmootSMSSettings, SMSDeliveryLog
from apps.core.amoot_sms import AmootSMSAPIError


class AmootSMSSettingsTests(APITestCase):
    settings_url = "/api/v1/manager/amoot-sms/"
    test_url = "/api/v1/manager/amoot-sms/test/"

    def setUp(self):
        super().setUp()
        self.crypto_settings = override_settings(
            PAYMENT_ENCRYPTION_KEY=Fernet.generate_key().decode("ascii")
        )
        self.crypto_settings.enable()

        self.manager = User.objects.create_user(
            phone="09120000101",
            password="StrongPassword123!",
            role=User.Role.MANAGER,
        )
        self.barber = User.objects.create_user(
            phone="09120000102",
            password="StrongPassword123!",
            role=User.Role.BARBER,
        )
        self.customer = User.objects.create_user(
            phone="09120000103",
            password="StrongPassword123!",
            role=User.Role.CUSTOMER,
        )

    def tearDown(self):
        self.crypto_settings.disable()
        super().tearDown()

    def test_only_manager_can_access_settings(self):
        for user in (self.barber, self.customer):
            with self.subTest(role=user.role):
                self.client.force_authenticate(user=user)
                response = self.client.get(self.settings_url)
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_unauthenticated_user_cannot_access_settings(self):
        response = self.client.get(self.settings_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_manager_can_save_token_without_exposing_it(self):
        self.client.force_authenticate(user=self.manager)
        token = "fake-amoot-test-token-123"

        response = self.client.patch(
            self.settings_url,
            {"api_token": token, "enabled": True},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["token_configured"])
        self.assertTrue(response.data["enabled"])
        self.assertNotIn(token, str(response.data))

        obj = AmootSMSSettings.objects.get(pk=1)
        self.assertNotIn(token, obj.api_token_encrypted)

    def test_sms_cannot_be_enabled_without_token(self):
        self.client.force_authenticate(user=self.manager)

        response = self.client.patch(
            self.settings_url,
            {"enabled": True},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        obj = AmootSMSSettings.objects.get(pk=1)
        self.assertFalse(obj.enabled)
        self.assertFalse(obj.api_token_encrypted)

    def test_connection_test_succeeds_with_saved_token(self):
        from unittest.mock import patch

        from apps.core.payment_crypto import encrypt_credentials

        token = "fake-amoot-test-token-456"
        AmootSMSSettings.objects.create(
            api_token_encrypted=encrypt_credentials({"api_token": token})
        )
        self.client.force_authenticate(user=self.manager)

        with patch("apps.core.views.account_status") as mocked_status:
            response = self.client.post(self.test_url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["connected"])
        self.assertNotIn(token, str(response.data))
        mocked_status.assert_called_once_with(token)

    def test_connection_failure_returns_gateway_error(self):
        from unittest.mock import patch

        from apps.core.payment_crypto import encrypt_credentials

        AmootSMSSettings.objects.create(
            api_token_encrypted=encrypt_credentials(
                {"api_token": "fake-amoot-test-token-789"}
            )
        )
        self.client.force_authenticate(user=self.manager)

        with patch(
            "apps.core.views.account_status",
            side_effect=AmootSMSAPIError("simulated failure"),
        ):
            response = self.client.post(self.test_url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)
        self.assertFalse(response.data["connected"])

    def test_wrong_encryption_key_returns_service_unavailable(self):
        from unittest.mock import patch
        from django.test import override_settings
        from cryptography.fernet import Fernet
        from apps.core.payment_crypto import encrypt_credentials

        encrypted = encrypt_credentials({"api_token": "fake-amoot-token"})
        AmootSMSSettings.objects.create(api_token_encrypted=encrypted)
        self.client.force_authenticate(user=self.manager)

        wrong_key = Fernet.generate_key().decode("ascii")
        with override_settings(PAYMENT_ENCRYPTION_KEY=wrong_key):
            with patch("apps.core.views.account_status") as mocked_status:
                response = self.client.post(self.test_url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertFalse(response.data["connected"])
        self.assertNotIn("fake-amoot-token", str(response.data))
        mocked_status.assert_not_called()

    def test_corrupted_token_returns_service_unavailable(self):
        from unittest.mock import patch

        corrupted_value = "not-a-valid-fernet-token"
        AmootSMSSettings.objects.create(api_token_encrypted=corrupted_value)
        self.client.force_authenticate(user=self.manager)

        with patch("apps.core.views.account_status") as mocked_status:
            response = self.client.post(self.test_url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertFalse(response.data["connected"])
        self.assertNotIn(corrupted_value, str(response.data))
        mocked_status.assert_not_called()

    def test_send_simple_uses_documented_request(self):
        from unittest.mock import patch, Mock
        from apps.core.amoot_sms import send_simple

        fake_response = Mock()
        fake_response.is_redirect = False
        fake_response.json.return_value = {
            "Data": [{
                "Status": "Queued",
                "MessageID": 12345,
                "Mobile": "09120000101",
            }]
        }

        with patch("apps.core.amoot_sms._amoot_post", return_value=fake_response) as mocked_post:
            result = send_simple("fake-token", "09120000101", "پیام آزمایشی")

        self.assertEqual(result["MessageID"], 12345)
        mocked_post.assert_called_once()
        args, kwargs = mocked_post.call_args
        self.assertTrue(args[0].endswith("/SendSimple"))
        self.assertEqual(kwargs["headers"], {"Authorization": "fake-token"})
        self.assertEqual(kwargs["data"]["Mobiles"], "09120000101")
        self.assertEqual(kwargs["data"]["SMSMessageText"], "پیام آزمایشی")
        self.assertEqual(kwargs["data"]["LineNumber"], "public")
        from datetime import datetime
        from datetime import timedelta
        sent_time = datetime.fromisoformat(kwargs["data"]["SendDateTime"])
        self.assertEqual(sent_time.utcoffset(), timedelta(hours=3, minutes=30))
        self.assertEqual(sent_time.strftime("%z"), "+0330")
        self.assertNotIn("fake-token", args[0])
        fake_response.raise_for_status.assert_called_once()

    def test_send_simple_rejects_invalid_mobile_without_request(self):
        from unittest.mock import patch
        from apps.core.amoot_sms import send_simple

        with patch("apps.core.amoot_sms._amoot_post") as mocked_post:
            with self.assertRaises(AmootSMSAPIError):
                send_simple("fake-token", "12345", "پیام آزمایشی")

        mocked_post.assert_not_called()

    def test_send_simple_detects_provider_allowed_hours_restriction(self):
        from unittest.mock import patch, Mock
        from apps.core.amoot_sms import send_simple, AmootSMSAPIError

        fake_response = Mock()
        fake_response.is_redirect = False
        fake_response.json.return_value = {
            "MessageText": None,
            "SMSPagesCount": 1,
            "CampaignID": 0,
            "Price": 0,
            "Data": None,
            "Status": "FromDateTimeIsAfterThanToDateTime",
            "StatusText": "Provider time restriction",
        }

        with patch("apps.core.amoot_sms._amoot_post", return_value=fake_response):
            with self.assertRaises(AmootSMSAPIError) as context:
                send_simple("fake-token", "09120000101", "Test message")

        self.assertEqual(context.exception.diagnostic_code, "OUTSIDE_ALLOWED_SEND_HOURS")
        fake_response.raise_for_status.assert_called_once()
    def test_send_simple_rejects_invalid_response(self):
        from unittest.mock import patch, Mock
        from apps.core.amoot_sms import send_simple

        fake_response = Mock()
        fake_response.is_redirect = False
        fake_response.json.return_value = {"Data": [{"Status": "Queued"}]}

        with patch("apps.core.amoot_sms._amoot_post", return_value=fake_response):
            with self.assertRaises(AmootSMSAPIError):
                send_simple("fake-token", "09120000101", "پیام آزمایشی")

    def test_iranian_mobile_normalization(self):
        from apps.core.views import normalize_iranian_mobile

        expected = '09120000101'
        variants = (
            '09120000101',
            '989120000101',
            '+989120000101',
            '00989120000101',
            '9120000101',
        )
        for value in variants:
            with self.subTest(value=value):
                self.assertEqual(normalize_iranian_mobile(value), expected)

        self.assertEqual(normalize_iranian_mobile('09120000102'), '09120000102')
        self.assertEqual(normalize_iranian_mobile('not-a-mobile'), '')

    def test_send_test_endpoint_accepts_manager_request(self):
        from unittest.mock import patch
        from apps.core.payment_crypto import encrypt_credentials

        AmootSMSSettings.objects.create(
            enabled=True,
            api_token_encrypted=encrypt_credentials({"api_token": "fake-send-token"}),
        )
        self.client.force_authenticate(user=self.manager)

        fake_result = {"Status": "Queued", "MessageID": 98765, "Mobile": "09120000101"}
        with patch("apps.core.views.send_simple", return_value=fake_result) as mocked_send:
            response = self.client.post(
                "/api/v1/manager/amoot-sms/send-test/",
                {"mobile": "09120000101"},
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["accepted"])
        self.assertEqual(response.data["message_id"], "98765")
        log = SMSDeliveryLog.objects.get(message_id=98765)
        self.assertEqual(log.mobile, "09120000101")
        self.assertEqual(log.provider_status, "Queued")
        self.assertEqual(log.message_type, SMSDeliveryLog.MessageType.TEST)
        self.assertEqual(log.created_by, self.manager)
        self.assertNotIn("fake-send-token", str(response.data))
        mocked_send.assert_called_once()
        args = mocked_send.call_args.args
        self.assertEqual(args[0], "fake-send-token")
        self.assertEqual(args[1], "09120000101")
        self.assertTrue(args[2])

    def test_send_test_endpoint_rejects_duplicate_message_id(self):
        from unittest.mock import patch
        from apps.core.payment_crypto import encrypt_credentials

        existing = SMSDeliveryLog.objects.create(
            message_id=98765,
            mobile="09120000109",
            provider_status="Existing",
            message_type=SMSDeliveryLog.MessageType.OTHER,
            created_by=self.barber,
        )
        AmootSMSSettings.objects.create(
            enabled=True,
            api_token_encrypted=encrypt_credentials({"api_token": "fake-send-token"}),
        )
        self.client.force_authenticate(user=self.manager)

        fake_result = {"Status": "Queued", "MessageID": 98765, "Mobile": "09120000101"}
        with patch("apps.core.views.send_simple", return_value=fake_result):
            response = self.client.post(
                "/api/v1/manager/amoot-sms/send-test/",
                {"mobile": "09120000101"},
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)
        self.assertEqual(response.data["diagnostic_code"], "DUPLICATE_MESSAGE_ID")
        self.assertEqual(SMSDeliveryLog.objects.count(), 1)
        existing.refresh_from_db()
        self.assertEqual(existing.mobile, "09120000109")
        self.assertEqual(existing.provider_status, "Existing")

    def test_send_test_endpoint_rejects_non_managers(self):
        from unittest.mock import patch
        from apps.core.payment_crypto import encrypt_credentials

        AmootSMSSettings.objects.create(
            enabled=True,
            api_token_encrypted=encrypt_credentials({"api_token": "fake-send-token"}),
        )

        for user in (self.barber, self.customer):
            self.client.force_authenticate(user=user)
            with patch("apps.core.views.send_simple") as mocked_send:
                response = self.client.post(
                    "/api/v1/manager/amoot-sms/send-test/",
                    {"mobile": "09120000101"},
                    format="json",
                )
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
            mocked_send.assert_not_called()

    def test_send_test_endpoint_requires_authentication(self):
        from unittest.mock import patch

        self.client.force_authenticate(user=None)
        with patch("apps.core.views.send_simple") as mocked_send:
            response = self.client.post(
                "/api/v1/manager/amoot-sms/send-test/",
                {"mobile": "09120000101"},
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        mocked_send.assert_not_called()

    def test_send_test_endpoint_rejects_disabled_sms(self):
        from unittest.mock import patch
        from apps.core.payment_crypto import encrypt_credentials

        AmootSMSSettings.objects.create(
            enabled=False,
            api_token_encrypted=encrypt_credentials({"api_token": "fake-send-token"}),
        )
        self.client.force_authenticate(user=self.manager)

        with patch("apps.core.views.send_simple") as mocked_send:
            response = self.client.post(
                "/api/v1/manager/amoot-sms/send-test/",
                {"mobile": "09120000101"},
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        mocked_send.assert_not_called()

    def test_send_test_endpoint_accepts_persian_and_arabic_digits(self):
        from unittest.mock import patch
        from apps.core.payment_crypto import encrypt_credentials

        AmootSMSSettings.objects.create(
            enabled=True,
            api_token_encrypted=encrypt_credentials({"api_token": "fake-send-token"}),
        )
        self.client.force_authenticate(user=self.manager)

        variants = ("09120000101", "۰۹۱۲۰۰۰۰۱۰۱", "٠٩١٢٠٠٠٠١٠١")
        for index, mobile in enumerate(variants, start=1):
            with self.subTest(mobile=mobile):
                fake_result = {
                    "Status": "Queued",
                    "MessageID": 99000 + index,
                    "Mobile": "09120000101",
                }
                with patch("apps.core.views.send_simple", return_value=fake_result) as mocked_send:
                    response = self.client.post(
                        "/api/v1/manager/amoot-sms/send-test/",
                        {"mobile": mobile},
                        format="json",
                    )

                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertEqual(mocked_send.call_args.args[1], "09120000101")
                self.assertTrue(
                    SMSDeliveryLog.objects.filter(message_id=99000 + index).exists()
                )
    def test_send_test_endpoint_accepts_persian_and_arabic_digits(self):
        from unittest.mock import patch
        from apps.core.payment_crypto import encrypt_credentials

        AmootSMSSettings.objects.create(
            enabled=True,
            api_token_encrypted=encrypt_credentials({"api_token": "fake-send-token"}),
        )
        self.client.force_authenticate(user=self.manager)

        variants = ("09120000101", "۰۹۱۲۰۰۰۰۱۰۱", "٠٩١٢٠٠٠٠١٠١")
        for index, mobile in enumerate(variants, start=1):
            with self.subTest(mobile=mobile):
                fake_result = {
                    "Status": "Queued",
                    "MessageID": 99000 + index,
                    "Mobile": "09120000101",
                }
                with patch("apps.core.views.send_simple", return_value=fake_result) as mocked_send:
                    response = self.client.post(
                        "/api/v1/manager/amoot-sms/send-test/",
                        {"mobile": mobile},
                        format="json",
                    )

                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertEqual(mocked_send.call_args.args[1], "09120000101")
                self.assertTrue(
                    SMSDeliveryLog.objects.filter(message_id=99000 + index).exists()
                )
    def test_send_test_endpoint_rejects_invalid_mobile(self):
        from unittest.mock import patch
        from apps.core.payment_crypto import encrypt_credentials

        AmootSMSSettings.objects.create(
            enabled=True,
            api_token_encrypted=encrypt_credentials({"api_token": "fake-send-token"}),
        )
        self.client.force_authenticate(user=self.manager)

        with patch("apps.core.views.send_simple") as mocked_send:
            response = self.client.post(
                "/api/v1/manager/amoot-sms/send-test/",
                {"mobile": "12345"},
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        mocked_send.assert_not_called()

    def test_send_test_endpoint_handles_provider_failure(self):
        from unittest.mock import patch
        from apps.core.amoot_sms import AmootSMSAPIError
        from apps.core.payment_crypto import encrypt_credentials

        AmootSMSSettings.objects.create(
            enabled=True,
            api_token_encrypted=encrypt_credentials({"api_token": "fake-send-token"}),
        )
        self.client.force_authenticate(user=self.manager)

        with patch("apps.core.views.send_simple", side_effect=AmootSMSAPIError("simulated failure")):
            response = self.client.post(
                "/api/v1/manager/amoot-sms/send-test/",
                {"mobile": "09120000101"},
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)
        self.assertEqual(response.data["diagnostic_code"], "PROVIDER_ERROR")
        self.assertNotIn("fake-send-token", str(response.data))

    def test_send_test_endpoint_returns_provider_time_restriction(self):
        from unittest.mock import patch
        from apps.core.amoot_sms import AmootSMSAPIError
        from apps.core.payment_crypto import encrypt_credentials

        AmootSMSSettings.objects.create(
            enabled=True,
            api_token_encrypted=encrypt_credentials({"api_token": "fake-send-token"}),
        )
        self.client.force_authenticate(user=self.manager)

        error = AmootSMSAPIError(
            "SMS sending is outside the provider's allowed time window.",
            "OUTSIDE_ALLOWED_SEND_HOURS",
        )
        with patch("apps.core.views.send_simple", side_effect=error):
            response = self.client.post(
                "/api/v1/manager/amoot-sms/send-test/",
                {"mobile": "09120000101"},
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)
        self.assertEqual(response.data["diagnostic_code"], "OUTSIDE_ALLOWED_SEND_HOURS")
        self.assertNotIn("fake-send-token", str(response.data))
    def test_send_test_endpoint_handles_corrupted_credentials(self):
        from unittest.mock import patch

        AmootSMSSettings.objects.create(
            enabled=True,
            api_token_encrypted="corrupted-encrypted-value",
        )
        self.client.force_authenticate(user=self.manager)

        with patch("apps.core.views.send_simple") as mocked_send:
            response = self.client.post(
                "/api/v1/manager/amoot-sms/send-test/",
                {"mobile": "09120000101"},
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertNotIn("corrupted-encrypted-value", str(response.data))
        mocked_send.assert_not_called()
    def test_get_delivery_uses_documented_request(self):
        from unittest.mock import patch, Mock
        from apps.core.amoot_sms import get_delivery

        fake_response = Mock()
        fake_response.is_redirect = False
        fake_response.json.return_value = {"Data": {"MessageID": 12345}}

        with patch("apps.core.amoot_sms._amoot_post", return_value=fake_response) as mocked_post:
            result = get_delivery("fake-token", 12345)

        self.assertEqual(result, {"Data": {"MessageID": 12345}})
        args, kwargs = mocked_post.call_args
        self.assertTrue(args[0].endswith("/GetDelivery"))
        self.assertEqual(kwargs["headers"], {"Authorization": "fake-token"})
        self.assertEqual(kwargs["data"], {"MessageID": "12345"})
        self.assertNotIn("fake-token", args[0])
        fake_response.raise_for_status.assert_called_once()

    def test_get_deliveries_uses_documented_request(self):
        from unittest.mock import patch, Mock
        from apps.core.amoot_sms import get_deliveries

        fake_response = Mock()
        fake_response.is_redirect = False
        fake_response.json.return_value = {"Data": []}

        with patch("apps.core.amoot_sms._amoot_post", return_value=fake_response) as mocked_post:
            result = get_deliveries("fake-token", [10001, 10002])

        self.assertEqual(result, {"Data": []})
        args, kwargs = mocked_post.call_args
        self.assertTrue(args[0].endswith("/GetDeliveries"))
        self.assertEqual(kwargs["headers"], {"Authorization": "fake-token"})
        self.assertEqual(kwargs["data"], {"ListMessageID": "10001,10002"})
        self.assertNotIn("fake-token", args[0])
        fake_response.raise_for_status.assert_called_once()

    def test_delivery_methods_reject_invalid_message_ids(self):
        from unittest.mock import patch
        from apps.core.amoot_sms import get_delivery, get_deliveries, AmootSMSAPIError

        with patch("apps.core.amoot_sms._amoot_post") as mocked_post:
            with self.assertRaises(AmootSMSAPIError):
                get_delivery("fake-token", 0)
            with self.assertRaises(AmootSMSAPIError):
                get_deliveries("fake-token", [])
            with self.assertRaises(AmootSMSAPIError):
                get_deliveries("fake-token", [10001, "invalid"])

        mocked_post.assert_not_called()

    def test_manager_can_check_sms_delivery(self):
        from unittest.mock import patch
        from apps.core.payment_crypto import encrypt_credentials

        token = "fake-amoot-delivery-token"
        AmootSMSSettings.objects.create(
            api_token_encrypted=encrypt_credentials({"api_token": token})
        )
        log = SMSDeliveryLog.objects.create(
            message_id=12345,
            mobile="09120000101",
            provider_status="Success",
            message_type=SMSDeliveryLog.MessageType.TEST,
        )
        self.client.force_authenticate(user=self.manager)

        provider_result = {
            "Data": {"MessageID": 12345, "DeliveryType": 1, "Cost": 0},
            "Status": "Success",
            "StatusText": "OK",
        }
        with patch("apps.core.views.get_delivery", return_value=provider_result) as mocked:
            response = self.client.get("/api/v1/manager/amoot-sms/delivery/12345/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["message_id"], "12345")
        self.assertEqual(response.data["delivery_type"], 1)
        self.assertEqual(response.data["provider_status"], "Success")
        mocked.assert_called_once_with(token, 12345)

        log.refresh_from_db()
        self.assertEqual(log.delivery_status, "1")
        self.assertIsNotNone(log.last_checked_at)
    def test_barber_can_check_delivery_and_customer_cannot(self):
        self.client.force_authenticate(user=self.barber)
        response = self.client.get(
            "/api/v1/manager/amoot-sms/delivery/12345/"
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

        self.client.force_authenticate(user=self.customer)
        response = self.client.get(
            "/api/v1/manager/amoot-sms/delivery/12345/"
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
    def test_unauthenticated_user_cannot_check_sms_delivery(self):
        self.client.force_authenticate(user=None)
        response = self.client.get(
            "/api/v1/manager/amoot-sms/delivery/12345/"
        )
        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
    def test_delivery_lookup_returns_not_found_for_unknown_message(self):
        from unittest.mock import patch

        self.client.force_authenticate(user=self.manager)
        with patch("apps.core.views.get_delivery") as mocked:
            response = self.client.get(
                "/api/v1/manager/amoot-sms/delivery/987654321/"
            )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        mocked.assert_not_called()
    def test_invalid_delivery_response_does_not_update_log(self):
        from unittest.mock import patch
        from apps.core.payment_crypto import encrypt_credentials

        token = "fake-amoot-invalid-response-token"
        AmootSMSSettings.objects.create(
            api_token_encrypted=encrypt_credentials({"api_token": token})
        )
        log = SMSDeliveryLog.objects.create(
            message_id=12346,
            mobile="09120000101",
            provider_status="Success",
            delivery_status="pending",
            message_type=SMSDeliveryLog.MessageType.TEST,
        )
        self.client.force_authenticate(user=self.manager)

        invalid_result = {
            "Data": {"MessageID": 99999, "DeliveryType": 1},
            "Status": "Success",
        }
        with patch(
            "apps.core.views.get_delivery",
            return_value=invalid_result,
        ):
            response = self.client.get(
                "/api/v1/manager/amoot-sms/delivery/12346/"
            )

        self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)
        log.refresh_from_db()
        self.assertEqual(log.delivery_status, "pending")
        self.assertIsNone(log.last_checked_at)

    def test_manager_can_list_sms_delivery_history(self):
        SMSDeliveryLog.objects.create(
            message_id=20001,
            mobile="09120000101",
            provider_status="Success",
            delivery_status="1",
            message_type=SMSDeliveryLog.MessageType.TEST,
        )
        self.client.force_authenticate(user=self.manager)

        response = self.client.get("/api/v1/manager/amoot-sms/deliveries/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["page"], 1)
        self.assertEqual(response.data["page_size"], 20)
        item = response.data["results"][0]
        self.assertEqual(item["message_id"], "20001")
        self.assertEqual(item["mobile"], "09120000101")
        self.assertEqual(item["provider_status"], "Success")
        self.assertEqual(item["delivery_status"], "1")
        self.assertNotIn("api_token", str(response.data))
        self.assertNotIn("message_text", item)

    def test_barber_can_list_delivery_history_and_customer_cannot(self):
        url = "/api/v1/manager/amoot-sms/deliveries/"
        self.client.force_authenticate(user=self.barber)
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.customer)
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
    def test_unauthenticated_user_cannot_list_sms_delivery_history(self):
        self.client.force_authenticate(user=None)
        response = self.client.get("/api/v1/manager/amoot-sms/deliveries/")
        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_sms_delivery_history_pagination_and_validation(self):
        for index in range(3):
            SMSDeliveryLog.objects.create(
                message_id=21000 + index,
                mobile="09120000101",
                provider_status="Success",
                message_type=SMSDeliveryLog.MessageType.TEST,
            )
        self.client.force_authenticate(user=self.manager)

        response = self.client.get(
            "/api/v1/manager/amoot-sms/deliveries/?page=2&page_size=2"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 3)
        self.assertEqual(response.data["page"], 2)
        self.assertEqual(len(response.data["results"]), 1)

        invalid = self.client.get(
            "/api/v1/manager/amoot-sms/deliveries/?page=0"
        )
        self.assertEqual(invalid.status_code, status.HTTP_400_BAD_REQUEST)

        oversized = self.client.get(
            "/api/v1/manager/amoot-sms/deliveries/?page_size=101"
        )
        self.assertEqual(oversized.status_code, status.HTTP_400_BAD_REQUEST)

    def test_manager_can_list_sms_delivery_history(self):
        SMSDeliveryLog.objects.create(
            message_id=910001,
            mobile="09120000111",
            provider_status="Success",
        )
        SMSDeliveryLog.objects.create(
            message_id=910002,
            mobile="09120000112",
            provider_status="Success",
            delivery_status="1",
        )

        self.client.force_authenticate(user=self.manager)
        response = self.client.get("/api/v1/manager/amoot-sms/deliveries/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(len(response.data["results"]), 2)
        item = response.data["results"][0]
        self.assertEqual(
            set(item.keys()),
            {
                "message_id",
                "mobile",
                "provider_status",
                "delivery_status",
                "message_type",
                "created_at",
                "last_checked_at",
            },
        )

    def test_barber_can_list_delivery_history_and_customer_cannot(self):
        url = "/api/v1/manager/amoot-sms/deliveries/"
        self.client.force_authenticate(user=self.barber)
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.customer)
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
    def test_unauthenticated_user_cannot_list_sms_delivery_history(self):
        response = self.client.get("/api/v1/manager/amoot-sms/deliveries/")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_sms_delivery_history_pagination(self):
        for message_id in (910011, 910012, 910013):
            SMSDeliveryLog.objects.create(
                message_id=message_id,
                mobile="09120000111",
                provider_status="Success",
            )

        self.client.force_authenticate(user=self.manager)
        response = self.client.get(
            "/api/v1/manager/amoot-sms/deliveries/?page=2&page_size=2"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 3)
        self.assertEqual(response.data["page"], 2)
        self.assertEqual(response.data["page_size"], 2)
        self.assertEqual(len(response.data["results"]), 1)

    def test_sms_delivery_history_rejects_invalid_pagination(self):
        self.client.force_authenticate(user=self.manager)
        for query in ("?page=0", "?page_size=101", "?page=abc"):
            response = self.client.get(
                f"/api/v1/manager/amoot-sms/deliveries/{query}"
            )
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

class SMSCampaignServiceTests(APITestCase):
    def setUp(self):
        self.crypto_settings = override_settings(
            PAYMENT_ENCRYPTION_KEY=Fernet.generate_key().decode("ascii")
        )
        self.crypto_settings.enable()
        self.manager = User.objects.create_user(
            phone="09120000201",
            password="StrongPassword123!",
            role=User.Role.MANAGER,
        )

    def tearDown(self):
        self.crypto_settings.disable()
        super().tearDown()

    def test_all_audience_includes_only_verified_valid_customers(self):
        from apps.core.models import SMSCampaign, SMSCampaignRecipient, SMSOutbox
        from apps.core.sms_services import create_sms_campaign

        eligible = User.objects.create_user(
            phone="09120000202",
            password="StrongPassword123!",
            role=User.Role.CUSTOMER,
            phone_verified=True,
        )
        User.objects.create_user(
            phone="09120000203",
            password="StrongPassword123!",
            role=User.Role.CUSTOMER,
            phone_verified=False,
        )
        User.objects.create_user(
            phone="09120000204",
            password="StrongPassword123!",
            role=User.Role.BARBER,
            phone_verified=True,
        )

        campaign = create_sms_campaign(
            name="Test campaign",
            body="پیام آزمایشی",
            created_by=self.manager,
            audience="all",
        )

        self.assertEqual(campaign.status, SMSCampaign.Status.QUEUED)
        self.assertEqual(campaign.total_recipients, 1)
        self.assertEqual(
            list(SMSCampaignRecipient.objects.filter(campaign=campaign).values_list("customer_id", flat=True)),
            [eligible.pk],
        )
        outbox = SMSOutbox.objects.get(campaign_recipient__campaign=campaign)
        self.assertEqual(outbox.recipient_id, eligible.pk)
        self.assertEqual(outbox.mobile, eligible.phone)
        self.assertEqual(outbox.status, SMSOutbox.Status.PENDING)

    def test_empty_audience_does_not_create_campaign(self):
        from django.core.exceptions import ValidationError
        from apps.core.models import SMSCampaign
        from apps.core.sms_services import create_sms_campaign

        with self.assertRaises(ValidationError):
            create_sms_campaign(
                name="Empty campaign",
                body="پیام آزمایشی",
                created_by=self.manager,
                audience="all",
            )

        self.assertEqual(SMSCampaign.objects.count(), 0)
    def test_single_audience_and_idempotency(self):
        from uuid import uuid4
        from apps.core.models import SMSCampaign, SMSCampaignRecipient, SMSOutbox
        from apps.core.sms_services import create_sms_campaign

        customer = User.objects.create_user(
            phone="09120000205",
            password="StrongPassword123!",
            role=User.Role.CUSTOMER,
            phone_verified=True,
        )
        key = uuid4()
        kwargs = {
            "name": "Single test",
            "body": "پیام آزمایشی",
            "created_by": self.manager,
            "audience": "single",
            "customer_id": customer.pk,
            "idempotency_key": key,
        }

        first = create_sms_campaign(**kwargs)
        second = create_sms_campaign(**kwargs)

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(SMSCampaign.objects.filter(idempotency_key=key).count(), 1)
        self.assertEqual(SMSCampaignRecipient.objects.filter(campaign=first).count(), 1)
        self.assertEqual(SMSOutbox.objects.filter(campaign_recipient__campaign=first).count(), 1)

    def test_selected_audience_creates_recipients_and_rejects_ineligible_ids(self):
        from django.core.exceptions import ValidationError
        from apps.core.models import SMSCampaign, SMSCampaignRecipient, SMSOutbox
        from apps.core.sms_services import create_sms_campaign

        first = User.objects.create_user(
            phone="09120000211", password="StrongPassword123!",
            role=User.Role.CUSTOMER, phone_verified=True,
        )
        second = User.objects.create_user(
            phone="09120000212", password="StrongPassword123!",
            role=User.Role.CUSTOMER, phone_verified=True,
        )
        inactive = User.objects.create_user(
            phone="09120000213", password="StrongPassword123!",
            role=User.Role.CUSTOMER, phone_verified=True, is_active=False,
        )

        campaign = create_sms_campaign(
            name="Selected test", body="Test message",
            created_by=self.manager, audience="selected",
            customer_ids=[second.pk, first.pk],
        )

        self.assertEqual(campaign.total_recipients, 2)
        self.assertEqual(
            set(SMSCampaignRecipient.objects.filter(campaign=campaign).values_list("customer_id", flat=True)),
            {first.pk, second.pk},
        )
        self.assertEqual(SMSOutbox.objects.filter(campaign_recipient__campaign=campaign).count(), 2)
        self.assertEqual(campaign.audience_filter, {
            "type": "selected", "customer_ids": sorted([first.pk, second.pk]),
        })

        with self.assertRaises(ValidationError):
            create_sms_campaign(
                name="Invalid selected", body="Test message",
                created_by=self.manager, audience="selected",
                customer_ids=[first.pk, inactive.pk],
            )

        self.assertEqual(SMSCampaign.objects.count(), 1)
    def test_filtered_audience_uses_server_side_customer_queryset(self):
        from apps.core.models import SMSCampaignRecipient, SMSOutbox
        from apps.core.sms_services import create_sms_campaign
        from apps.catalog.models import Service
        from apps.bookings.models import Appointment
        from datetime import timedelta
        from django.utils import timezone

        barber = User.objects.create_user(
            phone="09120000221", password="StrongPassword123!",
            role=User.Role.BARBER,
        )
        first = User.objects.create_user(
            phone="09120000222", password="StrongPassword123!",
            role=User.Role.CUSTOMER, phone_verified=True,
        )
        second = User.objects.create_user(
            phone="09120000223", password="StrongPassword123!",
            role=User.Role.CUSTOMER, phone_verified=True,
        )
        service = Service.objects.create(
            name="Filtered service", price=100000, duration_minutes=30,
        )
        starts_at = timezone.now() - timedelta(days=5)
        for customer in (first, second):
            Appointment.objects.create(
                customer=customer, barber=barber, service=service,
                starts_at=starts_at, ends_at=starts_at + timedelta(minutes=30),
                status=Appointment.Status.COMPLETED,
                service_name_snapshot=service.name,
                price_snapshot=service.price,
                duration_snapshot=service.duration_minutes,
            )

        campaign = create_sms_campaign(
            name="Filtered test", body="Test message",
            created_by=self.manager, audience="filtered",
            filters={
                "ranking": "most", "period": "3",
                "barber_id": str(barber.pk),
            },
        )

        self.assertEqual(campaign.total_recipients, 2)
        self.assertEqual(
            set(SMSCampaignRecipient.objects.filter(campaign=campaign).values_list("customer_id", flat=True)),
            {first.pk, second.pk},
        )
        self.assertEqual(SMSOutbox.objects.filter(campaign_recipient__campaign=campaign).count(), 2)
        self.assertEqual(campaign.audience_filter["type"], "filtered")
        self.assertEqual(campaign.audience_filter["filters"]["barber_id"], barber.pk)
class SMSTemplateAPITests(APITestCase):
    def setUp(self):
        from apps.core.models import SMSTemplate

        self.manager = User.objects.create_user(
            phone="09120000301", password="StrongPassword123!",
            role=User.Role.MANAGER,
        )
        self.barber = User.objects.create_user(
            phone="09120000302", password="StrongPassword123!",
            role=User.Role.BARBER,
        )
        self.customer = User.objects.create_user(
            phone="09120000303", password="StrongPassword123!",
            role=User.Role.CUSTOMER,
        )
        self.template = SMSTemplate.objects.create(
            event=SMSTemplate.Event.RECEIPT_APPROVED,
            name="Receipt approved",
            body="Hello {customer_name}",
            enabled=True,
        )
        self.list_url = "/api/v1/manager/sms/templates/"
        self.detail_url = self.list_url + self.template.event + "/"

    def test_manager_can_list_and_update_template(self):
        self.client.force_authenticate(user=self.manager)

        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

        response = self.client.patch(
            self.detail_url,
            {"body": "Hello {customer_name}", "enabled": False},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.template.refresh_from_db()
        self.assertFalse(self.template.enabled)
        self.assertEqual(self.template.updated_by_id, self.manager.pk)

    def test_barber_can_update_template(self):
        self.client.force_authenticate(user=self.barber)

        response = self.client.patch(
            self.detail_url,
            {"name": "Updated by barber"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.template.refresh_from_db()
        self.assertEqual(self.template.name, "Updated by barber")
        self.assertEqual(self.template.updated_by_id, self.barber.pk)

    def test_customer_cannot_access_templates(self):
        self.client.force_authenticate(user=self.customer)

        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        response = self.client.patch(
            self.detail_url,
            {"enabled": False},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_unsupported_template_variable_is_rejected(self):
        self.client.force_authenticate(user=self.manager)

        response = self.client.patch(
            self.detail_url,
            {"body": "Hello {unknown_variable}"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

class SMSCampaignAPITests(APITestCase):
    def setUp(self):
        from cryptography.fernet import Fernet

        self.crypto_settings = override_settings(
            PAYMENT_ENCRYPTION_KEY=Fernet.generate_key().decode("ascii")
        )
        self.crypto_settings.enable()
        self.addCleanup(self.crypto_settings.disable)

        self.manager = User.objects.create_user(
            phone="09120000401", password="StrongPassword123!",
            role=User.Role.MANAGER,
        )
        self.barber = User.objects.create_user(
            phone="09120000402", password="StrongPassword123!",
            role=User.Role.BARBER,
        )
        self.customer = User.objects.create_user(
            phone="09120000403", password="StrongPassword123!",
            role=User.Role.CUSTOMER, phone_verified=True,
        )
        self.list_url = "/api/v1/manager/sms/campaigns/"

    def test_manager_can_create_list_and_view_all_customer_campaign(self):
        from uuid import uuid4
        from apps.core.models import SMSCampaignRecipient

        User.objects.create_user(
            phone="09120000404", password="StrongPassword123!",
            role=User.Role.CUSTOMER, phone_verified=False,
        )
        self.client.force_authenticate(user=self.manager)
        key = str(uuid4())

        response = self.client.post(
            self.list_url,
            {
                "name": "All customers",
                "body": "Test campaign",
                "audience": "all",
                "idempotency_key": key,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        campaign_id = response.data["id"]
        self.assertEqual(response.data["total_recipients"], 1)
        self.assertEqual(
            SMSCampaignRecipient.objects.filter(campaign_id=campaign_id).count(),
            1,
        )

        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], campaign_id)

        response = self.client.get(f"{self.list_url}{campaign_id}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["campaign"]["body"], "Test campaign")
        self.assertEqual(response.data["recipients"]["count"], 1)
        self.assertEqual(
            response.data["recipients"]["results"][0]["mobile"],
            self.customer.phone,
        )

    def test_barber_can_create_single_customer_campaign(self):
        from uuid import uuid4

        self.client.force_authenticate(user=self.barber)
        response = self.client.post(
            self.list_url,
            {
                "name": "Single customer",
                "body": "Hello",
                "audience": "single",
                "customer_id": self.customer.pk,
                "idempotency_key": str(uuid4()),
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["total_recipients"], 1)

    def test_manager_can_create_campaign_for_multiple_selected_customers(self):
        from uuid import uuid4
        from apps.core.models import SMSCampaignRecipient

        second = User.objects.create_user(
            phone="09120000405", password="StrongPassword123!",
            role=User.Role.CUSTOMER, phone_verified=True,
        )
        self.client.force_authenticate(user=self.manager)
        response = self.client.post(
            self.list_url,
            {
                "name": "Selected customers",
                "body": "Hello",
                "audience": "selected",
                "customer_ids": [self.customer.pk, second.pk],
                "idempotency_key": str(uuid4()),
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["total_recipients"], 2)
        self.assertEqual(
            set(SMSCampaignRecipient.objects.filter(
                campaign_id=response.data["id"]
            ).values_list("customer_id", flat=True)),
            {self.customer.pk, second.pk},
        )
    def test_manager_can_create_campaign_for_all_filtered_customers(self):
        from datetime import timedelta
        from uuid import uuid4
        from django.utils import timezone
        from apps.catalog.models import Service
        from apps.bookings.models import Appointment
        from apps.core.models import SMSCampaignRecipient

        second = User.objects.create_user(
            phone="09120000406", password="StrongPassword123!",
            role=User.Role.CUSTOMER, phone_verified=True,
        )
        service = Service.objects.create(
            name="Filtered API service", price=100000, duration_minutes=30,
        )
        starts_at = timezone.now() - timedelta(days=5)
        for customer in (self.customer, second):
            Appointment.objects.create(
                customer=customer, barber=self.barber, service=service,
                starts_at=starts_at, ends_at=starts_at + timedelta(minutes=30),
                status=Appointment.Status.COMPLETED,
                service_name_snapshot=service.name,
                price_snapshot=service.price,
                duration_snapshot=service.duration_minutes,
            )

        self.client.force_authenticate(user=self.manager)
        response = self.client.post(
            self.list_url,
            {
                "name": "Filtered customers",
                "body": "Hello",
                "audience": "filtered",
                "filters": {
                    "ranking": "most",
                    "period": "3",
                    "barber_id": str(self.barber.pk),
                },
                "idempotency_key": str(uuid4()),
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["total_recipients"], 2)
        self.assertEqual(
            set(SMSCampaignRecipient.objects.filter(
                campaign_id=response.data["id"]
            ).values_list("customer_id", flat=True)),
            {self.customer.pk, second.pk},
        )
    def test_customer_cannot_access_campaigns(self):
        from uuid import uuid4

        self.client.force_authenticate(user=self.customer)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        response = self.client.post(
            self.list_url,
            {
                "name": "Forbidden",
                "body": "Hello",
                "audience": "all",
                "idempotency_key": str(uuid4()),
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_reusing_idempotency_key_with_different_payload_is_rejected(self):
        from uuid import uuid4

        self.client.force_authenticate(user=self.manager)
        key = str(uuid4())
        payload = {
            "name": "First campaign",
            "body": "First body",
            "audience": "all",
            "idempotency_key": key,
        }
        first = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)

        payload["body"] = "Different body"
        second = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(second.status_code, status.HTTP_400_BAD_REQUEST)

class SMSCampaignCustomerSearchAPITests(APITestCase):
    url = "/api/v1/manager/sms/campaign-customers/"

    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        from apps.catalog.models import Service
        from apps.bookings.models import Appointment

        self.manager = User.objects.create_user(
            phone="09120000501",
            password="StrongPassword123!",
            role=User.Role.MANAGER,
        )
        self.barber = User.objects.create_user(
            phone="09120000502",
            password="StrongPassword123!",
            role=User.Role.BARBER,
        )
        self.other_barber = User.objects.create_user(
            phone="09120000503",
            password="StrongPassword123!",
            role=User.Role.BARBER,
        )

        self.frequent = User.objects.create_user(
            phone="09120000504",
            password="StrongPassword123!",
            role=User.Role.CUSTOMER,
            first_name="Ali",
            last_name="Ahmadi",
            phone_verified=True,
        )
        self.rare = User.objects.create_user(
            phone="09120000505",
            password="StrongPassword123!",
            role=User.Role.CUSTOMER,
            first_name="Reza",
            last_name="Karimi",
            phone_verified=True,
        )
        self.unverified = User.objects.create_user(
            phone="09120000506",
            password="StrongPassword123!",
            role=User.Role.CUSTOMER,
            phone_verified=False,
        )
        self.no_visits = User.objects.create_user(
            phone="09120000507",
            password="StrongPassword123!",
            role=User.Role.CUSTOMER,
            phone_verified=True,
        )

        self.service = Service.objects.create(
            name="Test service",
            price=100000,
            duration_minutes=30,
        )

        self.now = timezone.now()

        def create_appointment(customer, barber, days_ago=5, appointment_status=None):
            starts_at = self.now - timedelta(days=days_ago)
            return Appointment.objects.create(
                customer=customer,
                barber=barber,
                service=self.service,
                starts_at=starts_at,
                ends_at=starts_at + timedelta(minutes=30),
                status=appointment_status or Appointment.Status.COMPLETED,
                service_name_snapshot=self.service.name,
                price_snapshot=self.service.price,
                duration_snapshot=self.service.duration_minutes,
            )

        create_appointment(self.frequent, self.barber, 5)
        create_appointment(self.frequent, self.barber, 10)
        create_appointment(self.frequent, self.barber, 15)
        create_appointment(self.frequent, self.other_barber, 20)

        create_appointment(self.rare, self.barber, 8)

        create_appointment(
            self.frequent,
            self.barber,
            2,
            Appointment.Status.PENDING,
        )

        create_appointment(self.unverified, self.barber, 3)

    def test_most_ranking_counts_only_completed_appointments(self):
        self.client.force_authenticate(user=self.manager)

        response = self.client.get(
            self.url,
            {"ranking": "most", "period": "3"},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(response.data["results"][0]["id"], self.frequent.pk)
        self.assertEqual(response.data["results"][0]["appointments_count"], 4)
        self.assertEqual(response.data["results"][1]["id"], self.rare.pk)
        self.assertEqual(response.data["results"][1]["appointments_count"], 1)

    def test_least_ranking_excludes_customers_without_completed_visits(self):
        self.client.force_authenticate(user=self.manager)

        response = self.client.get(
            self.url,
            {"ranking": "least", "period": "3"},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(response.data["results"][0]["id"], self.rare.pk)
        self.assertEqual(response.data["results"][0]["appointments_count"], 1)
        self.assertNotIn(
            self.no_visits.pk,
            [item["id"] for item in response.data["results"]],
        )

    def test_barber_filter_limits_appointment_counts(self):
        self.client.force_authenticate(user=self.manager)

        response = self.client.get(
            self.url,
            {
                "ranking": "most",
                "period": "3",
                "barber_id": self.other_barber.pk,
            },
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], self.frequent.pk)
        self.assertEqual(response.data["results"][0]["appointments_count"], 1)

    def test_search_supports_customer_name_and_phone(self):
        self.client.force_authenticate(user=self.manager)

        for query in ("Ali", "09120000504"):
            response = self.client.get(
                self.url,
                {"search": query, "period": "3"},
            )
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual(response.data["count"], 1)
            self.assertEqual(response.data["results"][0]["id"], self.frequent.pk)

    def test_barber_can_access_but_customer_cannot(self):
        self.client.force_authenticate(user=self.barber)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.frequent)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_invalid_custom_date_range_is_rejected(self):
        self.client.force_authenticate(user=self.manager)

        response = self.client.get(
            self.url,
            {
                "period": "custom",
                "start_date": "2026-12-20",
                "end_date": "2026-12-01",
            },
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)