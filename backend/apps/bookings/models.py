import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.db import models
from PIL import Image, UnidentifiedImageError
from apps.catalog.models import Service


def booking_receipt_storage():
    return FileSystemStorage(
        location=settings.BASE_DIR / "private_media",
        base_url="/private-receipts-not-public/",
    )


def booking_receipt_upload_path(instance, filename):
    extension = Path(filename).suffix.lower()
    return f"bookings/receipts/{uuid.uuid4().hex}{extension}"


def validate_booking_receipt(uploaded_file):
    if uploaded_file.size > 5 * 1024 * 1024:
        raise ValidationError("حجم تصویر رسید نباید بیشتر از ۵ مگابایت باشد.")
    try:
        uploaded_file.seek(0)
        image = Image.open(uploaded_file)
        if image.format not in {"JPEG", "PNG", "WEBP"}:
            raise ValidationError("فرمت تصویر باید JPG، PNG یا WEBP باشد.")
        image.verify()
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise ValidationError("فایل ارسالی یک تصویر معتبر نیست.")
    finally:
        uploaded_file.seek(0)


class Appointment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "در انتظار تأیید"
        CONFIRMED = "confirmed", "تأییدشده"
        REJECTED = "rejected", "ردشده"
        CANCELLED = "cancelled", "لغوشده"
        COMPLETED = "completed", "انجام‌شده"
        NO_SHOW = "no_show", "عدم مراجعه"

    class PaymentMethod(models.TextChoices):
        WALLET = "wallet", "کیف پول"
        CARD_TRANSFER = "card_transfer", "کارت به کارت"
        GATEWAY = "gateway", "درگاه بانکی"
        IN_PERSON = "in_person", "پرداخت حضوری"
        LEGACY = "legacy", "روش پرداخت ثبت‌نشده (نوبت قدیمی)"

    class PaymentStatus(models.TextChoices):
        PENDING = "pending", "در انتظار پرداخت"
        PAID = "paid", "پرداخت‌شده"
        FAILED = "failed", "ناموفق"
        EXPIRED = "expired", "مهلت پرداخت تمام‌شده"
        REFUNDED = "refunded", "بازپرداخت‌شده"
        NOT_REQUIRED = "not_required", "پرداخت برای این نوبت ثبت نشده"

    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="appointments")
    barber = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='barber_appointments')
    service = models.ForeignKey(Service, on_delete=models.PROTECT)
    starts_at = models.DateTimeField(db_index=True)
    ends_at = models.DateTimeField(db_index=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    customer_note = models.TextField(blank=True)
    manager_note = models.TextField(blank=True)
    cancellation_reason = models.TextField(blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="cancelled_appointments"
    )
    service_name_snapshot = models.CharField(max_length=120)
    price_snapshot = models.PositiveBigIntegerField()
    duration_snapshot = models.PositiveSmallIntegerField()
    deposit_amount = models.PositiveBigIntegerField(default=0)
    deposit_status = models.CharField(max_length=20, default="not_required")

    payment_method = models.CharField(max_length=20, choices=PaymentMethod.choices, default=PaymentMethod.WALLET)
    payment_status = models.CharField(
        max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.PENDING, db_index=True
    )
    payment_amount = models.PositiveBigIntegerField(default=0)
    amount_paid = models.PositiveBigIntegerField(default=0)
    amount_refunded = models.PositiveBigIntegerField(default=0)
    payment_deadline = models.DateTimeField(null=True, blank=True, db_index=True)
    receipt_attempts = models.PositiveSmallIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-starts_at"]
        indexes = [models.Index(fields=["starts_at", "ends_at", "status"])]

    @property
    def remaining_amount(self):
        if self.payment_status == self.PaymentStatus.NOT_REQUIRED:
            return 0
        return max(0, self.price_snapshot - self.amount_paid)

    def __str__(self):
        full_name = self.customer.get_full_name().strip()
        customer_label = full_name or self.customer.phone
        return f"نوبت {self.pk} - {customer_label}"


class BookingPaymentAttempt(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "در انتظار بررسی"
        APPROVED = "approved", "تأییدشده"
        REJECTED = "rejected", "ردشده"

    appointment = models.ForeignKey(Appointment, on_delete=models.PROTECT, related_name="payment_attempts")
    attempt_number = models.PositiveSmallIntegerField()
    receipt = models.ImageField(
        upload_to=booking_receipt_upload_path, storage=booking_receipt_storage,
        validators=[validate_booking_receipt], blank=True, null=True,
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    rejection_reason = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="booking_payment_reviews"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(
            fields=["appointment", "attempt_number"], name="unique_booking_payment_attempt"
        )]

    def __str__(self):
        return f"رسید نوبت {self.appointment_id} - تلاش {self.attempt_number}"


class BookingHold(models.Model):
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    expires_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
