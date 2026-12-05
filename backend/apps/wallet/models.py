
import uuid
from pathlib import Path

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError
from django.core.files.storage import FileSystemStorage

def private_receipt_storage():
    return FileSystemStorage(
        location=settings.BASE_DIR / "private_media",
        base_url="/private-receipts-not-public/",
    )

def receipt_upload_path(instance, filename):
    extension = Path(filename).suffix.lower()
    return f"wallet/receipts/{uuid.uuid4().hex}{extension}"


def validate_receipt_image(uploaded_file):
    # حداکثر حجم: ۵ مگابایت
    max_size = 5 * 1024 * 1024

    if uploaded_file.size > max_size:
        raise ValidationError("حجم تصویر رسید نباید بیشتر از ۵ مگابایت باشد.")

    allowed_formats = {"JPEG", "PNG", "WEBP"}

    try:
        uploaded_file.seek(0)

        image = Image.open(uploaded_file)

        if image.format not in allowed_formats:
            raise ValidationError(
                "فرمت تصویر باید JPG، PNG یا WEBP باشد."
            )

        image.verify()
        uploaded_file.seek(0)

    except ValidationError:
        raise

    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
    ):
        raise ValidationError("فایل ارسالی یک تصویر معتبر نیست.")

    finally:
        uploaded_file.seek(0)



class Wallet(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="wallet"
    )
    balance = models.PositiveBigIntegerField(
        default=0,
        verbose_name="موجودی (تومان)"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        full_name = self.user.get_full_name().strip()
        return f"کیف پول {full_name or self.user.phone}"


class WalletTransaction(models.Model):
    class Type(models.TextChoices):
        TOP_UP = "top_up", "شارژ کیف پول"
        PAYMENT = "payment", "پرداخت"
        REFUND = "refund", "بازگشت وجه"
        MANUAL_CREDIT = "manual_credit", "افزایش دستی"
        MANUAL_DEBIT = "manual_debit", "کاهش دستی"

    wallet = models.ForeignKey(
        Wallet,
        on_delete=models.PROTECT,
        related_name="transactions"
    )
    transaction_type = models.CharField(
        max_length=20,
        choices=Type.choices
    )
    amount = models.PositiveBigIntegerField(
        validators=[MinValueValidator(1)],
        verbose_name="مبلغ (تومان)"
    )
    balance_after = models.PositiveBigIntegerField(
        verbose_name="موجودی پس از تراکنش"
    )
    description = models.CharField(max_length=500, blank=True)
    reference = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False
    )
    top_up_request = models.OneToOneField(
        "WalletTopUpRequest",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="transaction"
    )
    appointment = models.ForeignKey(
        "bookings.Appointment", on_delete=models.PROTECT, null=True, blank=True,
        related_name="wallet_transactions",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="wallet_transactions_created"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["appointment"],
                condition=Q(appointment__isnull=False, transaction_type="payment"),
                name="unique_appointment_wallet_payment",
            ),
            models.UniqueConstraint(
                fields=["appointment"],
                condition=Q(appointment__isnull=False, transaction_type="refund"),
                name="unique_appointment_wallet_refund",
            ),
        ]

    def __str__(self):
        return f"{self.get_transaction_type_display()} - {self.amount} تومان"


class WalletTopUpRequest(models.Model):
    class PaymentMethod(models.TextChoices):
        CARD_TRANSFER = "card_transfer", "کارت به کارت"
        GATEWAY = "gateway", "درگاه بانکی"

    class Status(models.TextChoices):
        PENDING = "pending", "در انتظار بررسی"
        APPROVED = "approved", "تأیید شده"
        REJECTED = "rejected", "رد شده"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="wallet_topup_requests"
    )
    amount = models.PositiveBigIntegerField(
        validators=[MinValueValidator(1)],
        verbose_name="مبلغ (تومان)"
    )
    payment_method = models.CharField(
        max_length=20,
        choices=PaymentMethod.choices,
        default=PaymentMethod.CARD_TRANSFER
    )
    receipt = models.ImageField(
        upload_to=receipt_upload_path,
        storage=private_receipt_storage,
        null=True,
        blank=True,
        validators=[validate_receipt_image],
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING
    )
    rejection_reason = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="wallet_topup_reviews"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        full_name = self.user.get_full_name().strip()
        return f"درخواست شارژ {full_name or self.user.phone} - {self.amount} تومان"
