
import re

from django.db import transaction
from django.utils import timezone
from django.core.exceptions import ImproperlyConfigured

from apps.core.models import (
    AmootSMSSettings,
    SMSCampaign,
    SMSCampaignRecipient,
    SMSDeliveryLog,
    SMSOutbox,
)
from apps.core.payment_crypto import decrypt_credentials
from apps.core.amoot_sms import send_simple, AmootSMSAPIError


def _normalize_mobile(value):
    value = re.sub(r"[\s\-()]", "", str(value or "").strip())

    if value.startswith("+"):
        value = value[1:]

    if value.startswith("0098"):
        value = "0" + value[4:]
    elif value.startswith("98") and len(value) == 12:
        value = "0" + value[2:]

    return value


def _claim_next_message():
    now = timezone.now()

    with transaction.atomic():
        message = (
            SMSOutbox.objects
            .filter(
                status=SMSOutbox.Status.PENDING,
                next_attempt_at__lte=now,
            )
            .order_by("created_at", "pk")
            .first()
        )

        if message is None:
            return None

        claimed = SMSOutbox.objects.filter(
            pk=message.pk,
            status=SMSOutbox.Status.PENDING,
        ).update(
            status=SMSOutbox.Status.PROCESSING,
            locked_at=now,
            attempts=message.attempts + 1,
        )

        if claimed != 1:
            return None

    return SMSOutbox.objects.get(pk=message.pk)


def _refresh_campaign_status(campaign_id):
    if not campaign_id:
        return

    with transaction.atomic():
        campaign = SMSCampaign.objects.select_for_update().filter(
            pk=campaign_id
        ).first()
        if campaign is None:
            return

        recipients = SMSCampaignRecipient.objects.filter(
            campaign_id=campaign_id
        )
        total = recipients.count()
        sent = recipients.filter(
            status=SMSCampaignRecipient.Status.SENT
        ).count()
        failed = recipients.filter(
            status=SMSCampaignRecipient.Status.FAILED
        ).count()
        pending = recipients.filter(
            status__in=[
                SMSCampaignRecipient.Status.PENDING,
                SMSCampaignRecipient.Status.SENDING,
            ]
        ).exists()

        campaign.total_recipients = total
        campaign.sent_count = sent
        campaign.failed_count = failed

        if pending:
            campaign.status = SMSCampaign.Status.PROCESSING
            campaign.completed_at = None
        else:
            campaign.completed_at = timezone.now()
            if total and sent == total:
                campaign.status = SMSCampaign.Status.COMPLETED
            elif sent:
                campaign.status = SMSCampaign.Status.PARTIAL
            else:
                campaign.status = SMSCampaign.Status.FAILED

        campaign.save(update_fields=[
            "total_recipients", "sent_count", "failed_count",
            "status", "completed_at", "updated_at",
        ])


def _mark_campaign_sending(message):
    item = message.campaign_recipient
    if item is None:
        return

    item.status = SMSCampaignRecipient.Status.SENDING
    item.attempts = message.attempts
    item.save(update_fields=["status", "attempts", "updated_at"])

    campaign = item.campaign
    if campaign.status != SMSCampaign.Status.PROCESSING:
        campaign.status = SMSCampaign.Status.PROCESSING
        if campaign.started_at is None:
            campaign.started_at = timezone.now()
        campaign.save(update_fields=["status", "started_at", "updated_at"])


def _mark_campaign_sent(message):
    item = message.campaign_recipient
    if item is None:
        return

    item.status = SMSCampaignRecipient.Status.SENT
    item.attempts = message.attempts
    item.provider_message_id = message.provider_message_id
    item.provider_status = message.provider_status
    item.sent_at = message.sent_at
    item.last_error = ""
    item.save(update_fields=[
        "status", "attempts", "provider_message_id",
        "provider_status", "sent_at", "last_error", "updated_at",
    ])
    _refresh_campaign_status(item.campaign_id)


def _mark_failed(message, error_code):
    message.status = SMSOutbox.Status.FAILED
    message.last_error = str(error_code)[:500]
    message.save(update_fields=["status", "last_error", "updated_at"])

    item = message.campaign_recipient
    if item is not None:
        item.status = SMSCampaignRecipient.Status.FAILED
        item.attempts = message.attempts
        item.last_error = str(error_code)[:500]
        item.save(update_fields=["status", "attempts", "last_error", "updated_at"])
        _refresh_campaign_status(item.campaign_id)


def process_next_sms():
    message = _claim_next_message()

    if message is None:
        return {
            "processed": False,
            "reason": "queue_empty",
        }

    try:
        _mark_campaign_sending(message)
        settings_obj = AmootSMSSettings.objects.filter(pk=1).first()

        if (
            settings_obj is None
            or not settings_obj.enabled
            or not settings_obj.api_token_encrypted
        ):
            _mark_failed(message, "SMS_NOT_CONFIGURED")
            return {
                "processed": True,
                "status": "failed",
                "reason": "SMS_NOT_CONFIGURED",
            }

        credentials = decrypt_credentials(
            settings_obj.api_token_encrypted
        )
        token = credentials.get("api_token", "")

        if not token:
            _mark_failed(message, "INVALID_SMS_CREDENTIALS")
            return {
                "processed": True,
                "status": "failed",
                "reason": "INVALID_SMS_CREDENTIALS",
            }

        body_data = decrypt_credentials(message.encrypted_body)
        body = body_data.get("body", "")

        if not isinstance(body, str) or not body or len(body) > 500:
            _mark_failed(message, "INVALID_ENCRYPTED_MESSAGE")
            return {
                "processed": True,
                "status": "failed",
                "reason": "INVALID_ENCRYPTED_MESSAGE",
            }

        result = send_simple(
            token,
            message.mobile,
            body,
        )

        returned_mobile = _normalize_mobile(
            result.get("Mobile", "")
        )

        if returned_mobile != _normalize_mobile(message.mobile):
            _mark_failed(message, "RECIPIENT_MISMATCH")
            return {
                "processed": True,
                "status": "failed",
                "reason": "RECIPIENT_MISMATCH",
            }

        raw_message_id = result.get("MessageID")

        if isinstance(raw_message_id, bool):
            _mark_failed(message, "INVALID_MESSAGE_ID")
            return {
                "processed": True,
                "status": "failed",
                "reason": "INVALID_MESSAGE_ID",
            }

        try:
            message_id = int(raw_message_id)

            if (
                message_id <= 0
                or message_id > 9223372036854775807
                or str(message_id) != str(raw_message_id).strip()
            ):
                raise ValueError
        except (TypeError, ValueError, AttributeError):
            _mark_failed(message, "INVALID_MESSAGE_ID")
            return {
                "processed": True,
                "status": "failed",
                "reason": "INVALID_MESSAGE_ID",
            }

        log, created = SMSDeliveryLog.objects.get_or_create(
            message_id=message_id,
            defaults={
                "mobile": message.mobile,
                "provider_status": str(result.get("Status", ""))[:60],
                "message_type": (
                    message.message_type
                    if message.message_type in SMSDeliveryLog.MessageType.values
                    else SMSDeliveryLog.MessageType.OTHER
                ),
                "created_by": message.recipient,
            },
        )

        if not created:
            _mark_failed(message, "DUPLICATE_MESSAGE_ID")
            return {
                "processed": True,
                "status": "failed",
                "reason": "DUPLICATE_MESSAGE_ID",
            }

        message.status = SMSOutbox.Status.SENT
        message.sent_at = timezone.now()
        message.provider_message_id = message_id
        message.provider_status = str(result.get("Status", ""))[:60]
        message.last_error = ""
        message.save(update_fields=[
            "status",
            "sent_at",
            "provider_message_id",
            "provider_status",
            "last_error",
            "updated_at",
        ])

        _mark_campaign_sent(message)

        return {
            "processed": True,
            "status": "sent",
            "message_id": str(message_id),
        }

    except AmootSMSAPIError as exc:
        _mark_failed(
            message,
            exc.diagnostic_code or "AMOOT_SEND_ERROR",
        )
        return {
            "processed": True,
            "status": "failed",
            "reason": exc.diagnostic_code or "AMOOT_SEND_ERROR",
        }

    except ImproperlyConfigured:
        _mark_failed(message, "SMS_CONFIGURATION_ERROR")
        return {
            "processed": True,
            "status": "failed",
            "reason": "SMS_CONFIGURATION_ERROR",
        }

    except Exception:
        _mark_failed(message, "UNEXPECTED_PROCESSING_ERROR")
        return {
            "processed": True,
            "status": "failed",
            "reason": "UNEXPECTED_PROCESSING_ERROR",
        }
