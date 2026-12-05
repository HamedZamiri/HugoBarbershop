
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.test import TestCase, override_settings

from apps.accounts.models import User
from apps.core.models import (
    AmootSMSSettings,
    SMSCampaign,
    SMSCampaignRecipient,
    SMSDeliveryLog,
    SMSOutbox,
)
from apps.core.payment_crypto import encrypt_credentials
from apps.core.amoot_sms import AmootSMSAPIError


@override_settings(
    PAYMENT_ENCRYPTION_KEY=Fernet.generate_key().decode("ascii")
)
class SMSWorkerTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            phone="09120000101",
            password="StrongPassword123!",
            role=User.Role.MANAGER,
        )

        AmootSMSSettings.objects.create(
            pk=1,
            enabled=True,
            api_token_encrypted=encrypt_credentials({
                "api_token": "fake-amoot-token",
            }),
        )

        self.outbox = SMSOutbox.objects.create(
            recipient=self.user,
            mobile="09120000101",
            event_key="receipt_approved",
            message_type="notification",
            encrypted_body=encrypt_credentials({
                "body": "Your receipt was approved.",
            }),
        )

    @patch("apps.core.sms_worker.send_simple")
    def test_successful_send_creates_delivery_log(self, mock_send):
        mock_send.return_value = {
            "Status": "Success",
            "MessageID": 987654321,
            "Mobile": "09120000101",
        }

        from apps.core.sms_worker import process_next_sms

        result = process_next_sms()

        self.outbox.refresh_from_db()

        self.assertEqual(result["status"], "sent")
        self.assertEqual(result["message_id"], "987654321")
        self.assertEqual(self.outbox.status, SMSOutbox.Status.SENT)
        self.assertEqual(self.outbox.provider_message_id, 987654321)
        self.assertEqual(
            SMSDeliveryLog.objects.filter(
                message_id=987654321
            ).count(),
            1,
        )
        mock_send.assert_called_once()

    @patch("apps.core.sms_worker.send_simple")
    def test_network_error_does_not_retry_automatically(self, mock_send):
        mock_send.side_effect = AmootSMSAPIError(
            "Network error",
            "NETWORK_ERROR",
        )

        from apps.core.sms_worker import process_next_sms

        result = process_next_sms()

        self.outbox.refresh_from_db()

        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["reason"], "NETWORK_ERROR")
        self.assertEqual(self.outbox.status, SMSOutbox.Status.FAILED)
        self.assertEqual(self.outbox.attempts, 1)
        self.assertEqual(SMSDeliveryLog.objects.count(), 0)
        mock_send.assert_called_once()

    @patch("apps.core.sms_worker.send_simple")
    def test_empty_queue_does_not_call_provider(self, mock_send):
        self.outbox.status = SMSOutbox.Status.SENT
        self.outbox.save(update_fields=["status"])

        from apps.core.sms_worker import process_next_sms

        result = process_next_sms()

        self.assertFalse(result["processed"])
        self.assertEqual(result["reason"], "queue_empty")
        mock_send.assert_not_called()

    def _create_campaign_outbox(self):
        self.outbox.status = SMSOutbox.Status.SENT
        self.outbox.save(update_fields=["status"])

        campaign = SMSCampaign.objects.create(
            name="Worker test campaign",
            body="Campaign message",
            created_by=self.user,
            status=SMSCampaign.Status.QUEUED,
            total_recipients=1,
        )
        campaign_recipient = SMSCampaignRecipient.objects.create(
            campaign=campaign,
            customer=self.user,
            mobile="09120000101",
        )
        outbox = SMSOutbox.objects.create(
            recipient=self.user,
            campaign_recipient=campaign_recipient,
            mobile="09120000101",
            event_key="campaign",
            message_type="notification",
            encrypted_body=encrypt_credentials({
                "body": "Campaign message",
            }),
        )
        return campaign, campaign_recipient, outbox

    @patch("apps.core.sms_worker.send_simple")
    def test_campaign_success_updates_recipient_and_counts(self, mock_send):
        campaign, campaign_recipient, outbox = self._create_campaign_outbox()
        mock_send.return_value = {
            "Status": "Success",
            "MessageID": 987654322,
            "Mobile": "09120000101",
        }

        from apps.core.sms_worker import process_next_sms
        result = process_next_sms()

        campaign.refresh_from_db()
        campaign_recipient.refresh_from_db()
        outbox.refresh_from_db()

        self.assertEqual(result["status"], "sent")
        self.assertEqual(outbox.status, SMSOutbox.Status.SENT)
        self.assertEqual(campaign_recipient.status, SMSCampaignRecipient.Status.SENT)
        self.assertEqual(campaign_recipient.provider_message_id, 987654322)
        self.assertEqual(campaign.status, SMSCampaign.Status.COMPLETED)
        self.assertEqual(campaign.total_recipients, 1)
        self.assertEqual(campaign.sent_count, 1)
        self.assertEqual(campaign.failed_count, 0)
        self.assertIsNotNone(campaign.started_at)
        self.assertIsNotNone(campaign.completed_at)

    @patch("apps.core.sms_worker.send_simple")
    def test_campaign_failure_updates_recipient_and_counts(self, mock_send):
        campaign, campaign_recipient, outbox = self._create_campaign_outbox()
        mock_send.side_effect = AmootSMSAPIError("Network error", "NETWORK_ERROR")

        from apps.core.sms_worker import process_next_sms
        result = process_next_sms()

        campaign.refresh_from_db()
        campaign_recipient.refresh_from_db()
        outbox.refresh_from_db()

        self.assertEqual(result["status"], "failed")
        self.assertEqual(outbox.status, SMSOutbox.Status.FAILED)
        self.assertEqual(campaign_recipient.status, SMSCampaignRecipient.Status.FAILED)
        self.assertEqual(campaign_recipient.last_error, "NETWORK_ERROR")
        self.assertEqual(campaign.status, SMSCampaign.Status.FAILED)
        self.assertEqual(campaign.total_recipients, 1)
        self.assertEqual(campaign.sent_count, 0)
        self.assertEqual(campaign.failed_count, 1)