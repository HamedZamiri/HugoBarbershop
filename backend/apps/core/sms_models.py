import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class SMSTemplate(models.Model):
    class Event(models.TextChoices):
        REGISTRATION_OTP = "registration_otp", "Registration OTP"
        PASSWORD_RESET_OTP = "password_reset_otp", "Password reset OTP"
        RECEIPT_SUBMITTED = "receipt_submitted", "Receipt submitted"
        GATEWAY_PAYMENT_SUCCEEDED = "gateway_payment_succeeded", "Gateway payment succeeded"
        RECEIPT_APPROVED = "receipt_approved", "Receipt approved"
        RECEIPT_REJECTED = "receipt_rejected", "Receipt rejected"
        CUSTOMER_CANCELLED = "customer_cancelled", "Customer cancelled"
        APPOINTMENT_REJECTED = "appointment_rejected", "Appointment rejected"
        MANAGER_CANCELLED = "manager_cancelled", "Manager cancelled"
        REMINDER_4H = "reminder_4h", "Four-hour reminder"

    event = models.CharField(max_length=40, choices=Event.choices, unique=True)
    name = models.CharField(max_length=120)
    body = models.TextField()
    enabled = models.BooleanField(default=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="updated_sms_templates",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("event",)

    def __str__(self):
        return self.name


class SMSCampaign(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        QUEUED = "queued", "Queued"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        PARTIAL = "partial", "Partially completed"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    name = models.CharField(max_length=160)
    body = models.TextField()
    audience_filter = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
        related_name="created_sms_campaigns",
    )
    scheduled_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    total_recipients = models.PositiveIntegerField(default=0)
    sent_count = models.PositiveIntegerField(default=0)
    failed_count = models.PositiveIntegerField(default=0)
    idempotency_key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return self.name


class SMSCampaignRecipient(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Skipped"

    campaign = models.ForeignKey(SMSCampaign, on_delete=models.CASCADE, related_name="recipients")
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="sms_campaign_recipients",
    )
    mobile = models.CharField(max_length=13)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    provider_message_id = models.PositiveBigIntegerField(null=True, blank=True)
    provider_status = models.CharField(max_length=60, blank=True, default="")
    last_error = models.CharField(max_length=500, blank=True, default="")
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("id",)
        constraints = [
            models.UniqueConstraint(
                fields=("campaign", "customer"),
                condition=models.Q(customer__isnull=False),
                name="unique_sms_campaign_customer",
            ),
        ]
        indexes = [
            models.Index(fields=("campaign", "status")),
        ]

    def __str__(self):
        return f"Campaign #{self.campaign_id} - {self.mobile}"


class SMSOutbox(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="queued_sms",
    )
    campaign_recipient = models.OneToOneField(
        SMSCampaignRecipient, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="outbox",
    )
    mobile = models.CharField(max_length=13)
    event_key = models.CharField(max_length=40)
    message_type = models.CharField(max_length=20, default="notification")
    encrypted_body = models.TextField()
    idempotency_key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=3)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    locked_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    provider_message_id = models.PositiveBigIntegerField(null=True, blank=True)
    provider_status = models.CharField(max_length=60, blank=True, default="")
    last_error = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("created_at",)
        indexes = [
            models.Index(fields=("status", "next_attempt_at")),
        ]

    def __str__(self):
        return f"SMS outbox #{self.pk} - {self.mobile}"