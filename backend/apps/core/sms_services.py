
import re
import string
import uuid

from django.core.exceptions import ValidationError
from rest_framework.exceptions import ValidationError as DRFValidationError
from django.db import IntegrityError, transaction

from apps.accounts.models import User
from apps.core.models import SMSTemplate, SMSOutbox, SMSCampaign, SMSCampaignRecipient
from apps.core.payment_crypto import encrypt_credentials


MOBILE_PATTERN = re.compile(r"09\d{9}")
ALLOWED_MESSAGE_TYPES = {
    "otp",
    "booking",
    "reminder",
    "payment",
    "notification",
    "other",
}


ALLOWED_TEMPLATE_VARIABLES = {
    "registration_otp": {"code"},
    "password_reset_otp": {"code"},
    "receipt_submitted": {
        "customer_name", "service_name", "appointment_datetime",
        "amount", "attempt_number",
    },
    "gateway_payment_succeeded": {
        "customer_name", "service_name", "appointment_datetime",
        "amount", "status",
    },
    "receipt_approved": {
        "customer_name", "service_name", "appointment_datetime", "amount",
    },
    "receipt_rejected": {
        "customer_name", "service_name", "appointment_datetime",
        "amount", "reason", "remaining_attempts", "next_step",
    },
    "appointment_rejected": {
        "customer_name", "service_name", "appointment_datetime", "reason",
    },
    "customer_cancelled": {
        "customer_name", "service_name", "appointment_datetime",
    },
    "manager_cancelled": {
        "customer_name", "service_name", "appointment_datetime", "reason",
    },
    "reminder_4h": {
        "customer_name", "service_name", "appointment_datetime",
    },
}

def render_sms_template(event, context):
    template = SMSTemplate.objects.filter(
        event=event,
        enabled=True,
    ).first()

    if template is None:
        raise ValidationError("SMS template is missing or disabled.")

    if not isinstance(context, dict):
        raise ValidationError("Invalid SMS template context.")

    allowed_variables = ALLOWED_TEMPLATE_VARIABLES.get(event)
    if allowed_variables is None:
        raise ValidationError("Unsupported SMS template event.")

    if set(context) - allowed_variables:
        raise ValidationError("Unsupported SMS template context variable.")

    formatter = string.Formatter()

    try:
        for _, field_name, format_spec, conversion in formatter.parse(template.body):
            if field_name is None:
                continue

            if (
                not re.fullmatch(r"[a-z][a-z0-9_]*", field_name)
                or field_name not in allowed_variables
                or format_spec
                or conversion is not None
            ):
                raise ValidationError("Invalid SMS template variable.")

            if field_name not in context:
                raise ValidationError(
                    f"Missing SMS template variable: {field_name}"
                )

        message = template.body.format_map(context)

    except (ValueError, KeyError, IndexError) as exc:
        raise ValidationError("Could not render SMS template.") from exc

    if not message or len(message) > 500:
        raise ValidationError("Rendered SMS message is invalid.")

    return message


def enqueue_sms(
    *,
    event,
    context,
    recipient=None,
    mobile=None,
    message_type="notification",
    allow_unverified=False,
    idempotency_key=None,
):
    if message_type not in ALLOWED_MESSAGE_TYPES:
        raise ValidationError("Invalid SMS message type.")

    if recipient is not None:
        recipient_mobile = getattr(recipient, "phone", None)

        if not mobile:
            mobile = recipient_mobile

        if not allow_unverified and not getattr(
            recipient, "phone_verified", False
        ):
            raise ValidationError("Recipient phone is not verified.")

    if not isinstance(mobile, str) or not MOBILE_PATTERN.fullmatch(mobile):
        raise ValidationError("Invalid SMS recipient mobile number.")

    message = render_sms_template(event, context)

    encrypted_body = encrypt_credentials({"body": message})

    if idempotency_key is None:
        idempotency_key = uuid.uuid4()

    if not isinstance(idempotency_key, uuid.UUID):
        raise ValidationError("Idempotency key must be a UUID.")

    try:
        outbox, created = SMSOutbox.objects.get_or_create(
            idempotency_key=idempotency_key,
            defaults={
                "recipient": recipient,
                "mobile": mobile,
                "event_key": event,
                "message_type": message_type,
                "encrypted_body": encrypted_body,
            },
        )
    except IntegrityError as exc:
        raise ValidationError(
            "Could not safely enqueue SMS."
        ) from exc

    return outbox

def create_sms_campaign(
    *,
    name,
    body,
    created_by,
    audience,
    customer_id=None,
    customer_ids=None,
    filters=None,
    idempotency_key=None,
):
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 160:
        raise ValidationError("Invalid campaign name.")
    if not isinstance(body, str):
        raise ValidationError("Invalid campaign body.")
    body = body.strip()
    if not body or len(body) > 500:
        raise ValidationError("Campaign message must contain 1 to 500 characters.")

    if audience not in ("single", "all", "selected", "filtered"):
        raise ValidationError("Invalid campaign audience.")

    if audience == "single":
        if customer_id is None or customer_ids is not None or filters is not None:
            raise ValidationError("A single-recipient campaign requires only customer_id.")
        audience_filter = {"type": "single"}
    elif audience == "all":
        if customer_id is not None or customer_ids is not None or filters is not None:
            raise ValidationError("An all-customer campaign cannot include customer filters.")
        audience_filter = {"type": "all"}
    elif audience == "selected":
        if customer_id is not None or filters is not None:
            raise ValidationError("A selected campaign accepts customer_ids only.")
        if not isinstance(customer_ids, (list, tuple)) or not customer_ids:
            raise ValidationError("At least one customer must be selected.")
        if any(isinstance(item, bool) or not isinstance(item, int) or item < 1 for item in customer_ids):
            raise ValidationError("Customer IDs must be positive integers.")
        selected_ids = sorted(set(customer_ids))
        audience_filter = {"type": "selected", "customer_ids": selected_ids}
    else:
        if customer_id is not None or customer_ids is not None or not isinstance(filters, dict):
            raise ValidationError("A filtered campaign requires a filters object only.")
        from apps.core.sms_campaign_search import (
            get_campaign_customer_filters,
            campaign_customer_queryset,
        )
        try:
            normalized_filters = get_campaign_customer_filters(filters)
        except DRFValidationError as exc:
            raise ValidationError(getattr(exc, "detail", str(exc))) from exc

        stored_filters = {
            "ranking": normalized_filters["ranking"],
            "period": normalized_filters["period"],
            "barber_id": normalized_filters["barber_id"],
            "search": normalized_filters["search"],
        }
        if normalized_filters["period"] == "custom":
            stored_filters["start_date"] = normalized_filters["start_date"].isoformat()
            stored_filters["end_date"] = normalized_filters["end_date"].isoformat()
        audience_filter = {"type": "filtered", "filters": stored_filters}

    if idempotency_key is None:
        idempotency_key = uuid.uuid4()
    if not isinstance(idempotency_key, uuid.UUID):
        raise ValidationError("Idempotency key must be a UUID.")

    eligible_customers = User.objects.filter(
        role=User.Role.CUSTOMER,
        is_active=True,
        phone_verified=True,
        phone__regex=r"^09[0-9]{9}$",
    ).order_by("pk")

    if audience == "single":
        customers = eligible_customers.filter(pk=customer_id)
    elif audience == "all":
        customers = eligible_customers
    elif audience == "selected":
        customers = eligible_customers.filter(pk__in=selected_ids)
    else:
        customers = campaign_customer_queryset(normalized_filters)

    with transaction.atomic():
        campaign, created = SMSCampaign.objects.get_or_create(
            idempotency_key=idempotency_key,
            defaults={
                "name": name.strip(),
                "body": body,
                "audience_filter": audience_filter,
                "status": SMSCampaign.Status.QUEUED,
                "created_by": created_by,
            },
        )
        if not created:
            if (
                campaign.name != name.strip()
                or campaign.body != body
                or campaign.audience_filter != audience_filter
                or campaign.created_by_id != getattr(created_by, "pk", None)
            ):
                raise ValidationError("Idempotency key was already used for a different campaign.")
            return campaign

        if audience == "selected":
            found_ids = set(customers.values_list("pk", flat=True))
            if found_ids != set(selected_ids):
                raise ValidationError(
                    "Every selected customer must be active, verified, and have a valid mobile number."
                )

        encrypted_body = encrypt_credentials({"body": body})
        total = 0
        for customer in customers.iterator():
            recipient = SMSCampaignRecipient.objects.create(
                campaign=campaign,
                customer=customer,
                mobile=customer.phone,
            )
            SMSOutbox.objects.create(
                recipient=customer,
                campaign_recipient=recipient,
                mobile=customer.phone,
                event_key="campaign",
                message_type="notification",
                encrypted_body=encrypted_body,
                idempotency_key=uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    f"hugo-barbershop:sms-campaign:{campaign.pk}:{customer.pk}",
                ),
            )
            total += 1

        if total == 0:
            raise ValidationError("No eligible verified customers were found.")
        campaign.total_recipients = total
        campaign.save(update_fields=["total_recipients", "updated_at"])

    return campaign
