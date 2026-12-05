from django.conf import settings
from django.db import models
import uuid
from django.core.validators import MinValueValidator, MaxValueValidator
class SiteSettings(models.Model):
    class BookingMode(models.TextChoices):
        APPROVAL = "approval", "نیازمند تأیید مدیر"
        INSTANT = "instant", "تأیید خودکار"
    class DepositMode(models.TextChoices):
        DISABLED = "disabled", "بدون بیعانه"
        OPTIONAL = "optional", "اختیاری"
        REQUIRED = "required", "اجباری"
    salon_name = models.CharField(max_length=120, default="Hugo Barbershop")
    booking_mode = models.CharField(max_length=20, choices=BookingMode.choices, default=BookingMode.APPROVAL)
    deposit_mode = models.CharField(max_length=20, choices=DepositMode.choices, default=DepositMode.DISABLED)
    deposit_fraction = models.DecimalField(max_digits=5, decimal_places=4, default=0.3333, validators=[MinValueValidator(0.0001), MaxValueValidator(1)])
    reschedule_cutoff_hours = models.PositiveSmallIntegerField(default=3)
    updated_at = models.DateTimeField(auto_now=True)

class PaymentGateway(models.Model):
    class Environment(models.TextChoices):
        SANDBOX = "sandbox", "Sandbox"
        PRODUCTION = "production", "Production"

    provider_code = models.SlugField(max_length=60)
    name = models.CharField(max_length=120)
    environment = models.CharField(
        max_length=20,
        choices=Environment.choices,
        default=Environment.SANDBOX,
    )
    credentials_encrypted = models.TextField(blank=True, default="")
    enabled = models.BooleanField(default=False)
    is_default = models.BooleanField(default=False)
    priority = models.PositiveSmallIntegerField(default=100)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("priority", "name")
        constraints = [
            models.UniqueConstraint(
                fields=("provider_code", "name", "environment"),
                name="unique_gateway_provider_name_env",
            )
        ]

    def __str__(self):
        return f"{self.name} ({self.environment})"

class PaymentTransaction(models.Model):
    class Purpose(models.TextChoices):
        APPOINTMENT = "appointment", "?????? ????"
        WALLET_TOP_UP = "wallet_top_up", "???? ??? ???"

    class Status(models.TextChoices):
        INITIATED = "initiated", "????????"
        PENDING = "pending", "?? ?????? ????? ????"
        SUCCESS = "success", "????"
        FAILED = "failed", "??????"
        CANCELLED = "cancelled", "??????"
        REFUNDED = "refunded", "?????????????"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payment_transactions",
    )
    gateway = models.ForeignKey(
        PaymentGateway,
        on_delete=models.PROTECT,
        related_name="transactions",
    )
    purpose = models.CharField(max_length=20, choices=Purpose.choices)
    appointment = models.ForeignKey(
        "bookings.Appointment",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="gateway_transactions",
    )
    top_up_request = models.ForeignKey(
        "wallet.WalletTopUpRequest",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="gateway_transactions",
    )
    amount = models.PositiveBigIntegerField(
        validators=[MinValueValidator(1)],
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.INITIATED,
        db_index=True,
    )
    idempotency_key = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
    )
    authority = models.CharField(max_length=160, blank=True, default="")
    provider_reference = models.CharField(max_length=160, blank=True, default="")
    provider_data = models.JSONField(default=dict, blank=True)
    failure_reason = models.TextField(blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(
                check=(
                    models.Q(
                        purpose="appointment",
                        appointment__isnull=False,
                        top_up_request__isnull=True,
                    )
                    | models.Q(
                        purpose="wallet_top_up",
                        appointment__isnull=True,
                        top_up_request__isnull=False,
                    )
                ),
                name="payment_transaction_exactly_one_target",
            ),
            models.UniqueConstraint(
                fields=("gateway", "authority"),
                condition=~models.Q(authority=""),
                name="unique_gateway_authority",
            ),
            models.UniqueConstraint(
                fields=("gateway", "provider_reference"),
                condition=~models.Q(provider_reference=""),
                name="unique_gateway_provider_reference",
            ),
            models.UniqueConstraint(
                fields=("appointment",),
                condition=models.Q(appointment__isnull=False, status="success"),
                name="unique_success_gateway_appointment",
            ),
            models.UniqueConstraint(
                fields=("top_up_request",),
                condition=models.Q(top_up_request__isnull=False, status="success"),
                name="unique_success_gateway_topup",
            ),
        ]

    def __str__(self):
        return f"{self.get_purpose_display()} #{self.pk} - {self.amount}"
class AmootSMSSettings(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    enabled = models.BooleanField(default=False)
    api_token_encrypted = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def __str__(self):
        return "Amoot SMS settings"
class SMSDeliveryLog(models.Model):
    class MessageType(models.TextChoices):
        TEST = "test", "Test"
        OTP = "otp", "OTP"
        BOOKING = "booking", "Booking"
        REMINDER = "reminder", "Reminder"
        PAYMENT = "payment", "Payment"
        NOTIFICATION = "notification", "Notification"
        OTHER = "other", "Other"

    message_id = models.PositiveBigIntegerField(unique=True)
    mobile = models.CharField(max_length=13)
    provider_status = models.CharField(max_length=60, blank=True, default="")
    delivery_status = models.CharField(max_length=60, blank=True, default="")
    message_type = models.CharField(max_length=20, choices=MessageType.choices, default=MessageType.OTHER)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="sms_delivery_logs")
    last_checked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("delivery_status", "created_at")),
            models.Index(fields=("mobile", "created_at")),
        ]

    def __str__(self):
        return f"SMS #{self.message_id} to {self.mobile}"

from .sms_models import SMSTemplate, SMSCampaign, SMSCampaignRecipient, SMSOutbox
