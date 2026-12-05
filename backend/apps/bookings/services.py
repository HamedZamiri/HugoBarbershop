import logging
import uuid

from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings

from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import User
from apps.core.sms_services import enqueue_sms
from .jalali_utils import format_jalali_datetime, to_persian_digits
from apps.core.models import SiteSettings
from apps.scheduling.models import BlockedPeriod, BusinessHours
from apps.wallet.models import Wallet, WalletTransaction
from .models import Appointment, BookingHold, BookingPaymentAttempt

ACTIVE_STATUSES = [Appointment.Status.PENDING, Appointment.Status.CONFIRMED]
CUSTOMER_CANCELLATION_LIMIT = timedelta(hours=3)
FIRST_RECEIPT_WINDOW = timedelta(minutes=30)
SECOND_RECEIPT_WINDOW = timedelta(minutes=30)
THIRD_RECEIPT_WINDOW = timedelta(minutes=15)

logger = logging.getLogger(__name__)

def _enqueue_booking_sms(event, recipient, context, source_key, message_type="notification"):
    if recipient is None:
        return
    try:
        enqueue_sms(
            event=event,
            recipient=recipient,
            context=context,
            message_type=message_type,
            idempotency_key=uuid.uuid5(
                uuid.NAMESPACE_URL,
                f"hugo-barbershop:sms:{event}:{source_key}",
            ),
        )
    except Exception:
        logger.exception("Could not enqueue booking SMS event=%s source=%s", event, source_key)


def _schedule_booking_sms(event, recipient, context, source_key, message_type="notification"):
    if recipient is None:
        return
    transaction.on_commit(
        lambda: _enqueue_booking_sms(event, recipient, context, source_key, message_type)
    )


def _format_sms_amount(amount):
    value = f"{int(amount):,}".replace(",", "٬")
    return f"{to_persian_digits(value)} تومان"


def _sms_customer_name(user):
    if user is None:
        return "مشتری گرامی"
    name = f"{user.first_name or ''} {user.last_name or ''}".strip()
    return name or "مشتری گرامی"


def _site_settings():
    return SiteSettings.objects.first()


def _booking_mode():
    obj = _site_settings()
    return obj.booking_mode if obj else getattr(settings, "BOOKING_MODE", "approval")


def _deposit_config():
    obj = _site_settings()
    if obj:
        return obj.deposit_mode, Decimal(obj.deposit_fraction)
    return (
        getattr(settings, "DEPOSIT_MODE", "disabled"),
        Decimal(str(getattr(settings, "DEPOSIT_FRACTION", "0.333333"))),
    )


def _lock_booking_day(starts_at):
    if connection.vendor == "postgresql":
        lock_key = int(starts_at.strftime("%Y%m%d"))
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [lock_key])


def _close_pending_payment_attempts(appointment, actor, reason):
    now = timezone.now()
    appointment.payment_attempts.filter(status=BookingPaymentAttempt.Status.PENDING).update(
        status=BookingPaymentAttempt.Status.REJECTED,
        rejection_reason=reason,
        reviewed_by=actor,
        reviewed_at=now,
    )
    if appointment.payment_status == Appointment.PaymentStatus.PENDING:
        appointment.payment_status = Appointment.PaymentStatus.FAILED
        appointment.payment_deadline = None
        appointment.save(update_fields=["payment_status", "payment_deadline", "updated_at"])


def _refund_paid_amount(appointment, actor=None):
    """Credit the paid amount to the customer's wallet once, in the same transaction."""
    if appointment.amount_paid <= 0 or appointment.payment_status == Appointment.PaymentStatus.REFUNDED:
        return 0
    existing_refund = WalletTransaction.objects.filter(
        appointment=appointment, transaction_type=WalletTransaction.Type.REFUND
    ).first()
    if existing_refund:
        appointment.payment_status = Appointment.PaymentStatus.REFUNDED
        appointment.amount_refunded = existing_refund.amount
        appointment.save(update_fields=["payment_status", "amount_refunded", "updated_at"])
        return 0

    wallet, _ = Wallet.objects.get_or_create(user=appointment.customer)
    wallet = Wallet.objects.select_for_update().get(pk=wallet.pk)
    wallet.balance += appointment.amount_paid
    wallet.save(update_fields=["balance", "updated_at"])
    WalletTransaction.objects.create(
        wallet=wallet,
        transaction_type=WalletTransaction.Type.REFUND,
        amount=appointment.amount_paid,
        balance_after=wallet.balance,
        description=f"بازپرداخت وجه نوبت لغوشده شماره {appointment.pk}",
        appointment=appointment,
        created_by=actor,
    )
    appointment.payment_status = Appointment.PaymentStatus.REFUNDED
    appointment.amount_refunded = appointment.amount_paid
    appointment.save(update_fields=["payment_status", "amount_refunded", "updated_at"])
    return appointment.amount_paid


@transaction.atomic
def create_appointment(*, customer, service, barber, starts_at, customer_note="", payment_method="wallet", payment_option="full"):
    if timezone.is_naive(starts_at):
        raise ValueError("زمان شروع باید timezone-aware باشد.")
    starts_at = starts_at.astimezone(timezone.get_current_timezone())
    now = timezone.now()
    if starts_at <= now:
        raise ValueError("زمان انتخابی باید در آینده باشد.")
    if not service.is_active:
        raise ValueError("این خدمت در حال حاضر فعال نیست.")
    if barber.role != User.Role.BARBER or not barber.is_active:
        raise ValueError("Selected barber is inactive or invalid.")
    if service.price < 1 or service.duration_minutes < 1:
        raise ValueError("قیمت یا مدت‌زمان خدمت معتبر نیست.")

    if payment_method == Appointment.PaymentMethod.GATEWAY:
        raise ValueError("درگاه بانکی هنوز فعال نشده است.")
    if payment_method not in (Appointment.PaymentMethod.WALLET, Appointment.PaymentMethod.CARD_TRANSFER):
        raise ValueError("روش پرداخت نامعتبر است.")
    if payment_option not in ("full", "deposit"):
        raise ValueError("نوع مبلغ پرداخت نامعتبر است.")

    deposit_mode, deposit_fraction = _deposit_config()
    if deposit_mode not in dict(SiteSettings.DepositMode.choices):
        raise ValueError("حالت بیعانه در تنظیمات معتبر نیست.")
    if deposit_fraction <= 0 or deposit_fraction > 1:
        raise ValueError("درصد بیعانه در تنظیمات باید بیشتر از صفر و حداکثر ۱۰۰ درصد باشد.")
    configured_deposit = 0 if deposit_mode == SiteSettings.DepositMode.DISABLED else int(
        (Decimal(service.price) * deposit_fraction).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )
    if payment_option == "deposit" and deposit_mode == SiteSettings.DepositMode.DISABLED:
        raise ValueError("پرداخت بیعانه در حال حاضر فعال نیست؛ لطفاً پرداخت کامل را انتخاب کنید.")
    if payment_option == "deposit" and configured_deposit < 1:
        raise ValueError("مبلغ بیعانه در تنظیمات معتبر نیست.")

    amount_due = configured_deposit if payment_option == "deposit" else int(service.price)
    ends_at = starts_at + timedelta(minutes=service.duration_minutes)
    local_start = timezone.localtime(starts_at)
    local_end = timezone.localtime(ends_at)
    if local_start.date() != local_end.date():
        raise ValueError("نوبت نمی‌تواند از نیمه‌شب عبور کند.")

    business_hours = BusinessHours.objects.filter(
        weekday=local_start.weekday(), is_open=True
    ).first()
    if not business_hours or not business_hours.opens_at or not business_hours.closes_at:
        raise ValueError("سالن در روز انتخاب‌شده تعطیل است.")
    if local_start.time() < business_hours.opens_at or local_end.time() > business_hours.closes_at:
        raise ValueError("زمان انتخاب‌شده خارج از ساعت کاری سالن است.")
    if (
        business_hours.break_starts_at
        and business_hours.break_ends_at
        and local_start.time() < business_hours.break_ends_at
        and local_end.time() > business_hours.break_starts_at
    ):
        raise ValueError("زمان انتخاب‌شده با ساعت استراحت سالن تداخل دارد.")

    _lock_booking_day(starts_at)
    BookingHold.objects.filter(expires_at__lte=now).delete()
    overlap = Appointment.objects.filter(
        Q(barber=barber) | Q(barber__isnull=True),
        status__in=ACTIVE_STATUSES, starts_at__lt=ends_at, ends_at__gt=starts_at
    ).exists()
    hold_overlap = BookingHold.objects.filter(
        expires_at__gt=now, starts_at__lt=ends_at, ends_at__gt=starts_at
    ).exists()
    blocked = BlockedPeriod.objects.filter(starts_at__lt=ends_at, ends_at__gt=starts_at).exists()
    if overlap or hold_overlap or blocked:
        raise ValueError("این بازه زمانی دیگر در دسترس نیست.")

    is_wallet = payment_method == Appointment.PaymentMethod.WALLET
    booking_mode = _booking_mode()
    appointment = Appointment.objects.create(
        customer=customer,
        barber=barber,
        service=service,
        starts_at=starts_at,
        ends_at=ends_at,
        status=(Appointment.Status.CONFIRMED if is_wallet and booking_mode == "instant" else Appointment.Status.PENDING),
        customer_note=customer_note,
        service_name_snapshot=service.name,
        price_snapshot=service.price,
        duration_snapshot=service.duration_minutes,
        deposit_amount=configured_deposit,
        deposit_status=("paid" if is_wallet and configured_deposit and amount_due >= configured_deposit
                        else "pending" if configured_deposit else "not_required"),
        payment_method=payment_method,
        payment_status=Appointment.PaymentStatus.PAID if is_wallet else Appointment.PaymentStatus.PENDING,
        payment_amount=amount_due,
        amount_paid=amount_due if is_wallet else 0,
        payment_deadline=None if is_wallet else now + FIRST_RECEIPT_WINDOW,
    )

    if is_wallet:
        wallet, _ = Wallet.objects.get_or_create(user=customer)
        wallet = Wallet.objects.select_for_update().get(pk=wallet.pk)
        if wallet.balance < amount_due:
            raise ValueError("موجودی کیف پول برای این پرداخت کافی نیست.")
        wallet.balance -= amount_due
        wallet.save(update_fields=["balance", "updated_at"])
        WalletTransaction.objects.create(
            wallet=wallet,
            transaction_type=WalletTransaction.Type.PAYMENT,
            amount=amount_due,
            balance_after=wallet.balance,
            description=f"پرداخت نوبت شماره {appointment.pk}",
            appointment=appointment,
            created_by=customer,
        )
    return appointment



@transaction.atomic
def create_manual_appointment(
    *, customer, service, starts_at, created_by, payment_method, customer_note=""
):
    """Create an immediately confirmed appointment by a manager or barber."""

    if timezone.is_naive(starts_at):
        raise ValueError("زمان شروع باید timezone-aware باشد.")

    starts_at = starts_at.astimezone(timezone.get_current_timezone())
    now = timezone.now()

    if starts_at <= now:
        raise ValueError("زمان انتخابی باید در آینده باشد.")

    if getattr(customer, "role", None) != "customer" or not customer.is_active:
        raise ValueError("فقط برای مشتری فعال می‌توان نوبت ثبت کرد.")

    if not service.is_active:
        raise ValueError("این خدمت در حال حاضر فعال نیست.")

    if service.price < 1 or service.duration_minutes < 1:
        raise ValueError("قیمت یا مدت‌زمان خدمت معتبر نیست.")

    if payment_method not in (
        Appointment.PaymentMethod.IN_PERSON,
        Appointment.PaymentMethod.WALLET,
    ):
        raise ValueError("روش پرداخت نامعتبر است.")

    amount_due = int(service.price)
    ends_at = starts_at + timedelta(minutes=service.duration_minutes)

    local_start = timezone.localtime(starts_at)
    local_end = timezone.localtime(ends_at)

    if local_start.date() != local_end.date():
        raise ValueError("نوبت نمی‌تواند از نیمه‌شب عبور کند.")

    business_hours = BusinessHours.objects.filter(
        weekday=local_start.weekday(), is_open=True
    ).first()

    if not business_hours or not business_hours.opens_at or not business_hours.closes_at:
        raise ValueError("سالن در روز انتخاب‌شده تعطیل است.")

    if (
        local_start.time() < business_hours.opens_at
        or local_end.time() > business_hours.closes_at
    ):
        raise ValueError("زمان انتخاب‌شده خارج از ساعت کاری سالن است.")

    if (
        business_hours.break_starts_at
        and business_hours.break_ends_at
        and local_start.time() < business_hours.break_ends_at
        and local_end.time() > business_hours.break_starts_at
    ):
        raise ValueError("زمان انتخاب‌شده با ساعت استراحت تداخل دارد.")

    _lock_booking_day(starts_at)

    BookingHold.objects.filter(expires_at__lte=now).delete()

    overlap = Appointment.objects.filter(
        status__in=ACTIVE_STATUSES,
        starts_at__lt=ends_at,
        ends_at__gt=starts_at,
    ).exists()

    hold_overlap = BookingHold.objects.filter(
        expires_at__gt=now,
        starts_at__lt=ends_at,
        ends_at__gt=starts_at,
    ).exists()

    blocked = BlockedPeriod.objects.filter(
        starts_at__lt=ends_at,
        ends_at__gt=starts_at,
    ).exists()

    if overlap or hold_overlap or blocked:
        raise ValueError("این بازه زمانی دیگر در دسترس نیست.")

    is_wallet = payment_method == Appointment.PaymentMethod.WALLET

    appointment = Appointment.objects.create(
        customer=customer,
        service=service,
        starts_at=starts_at,
        ends_at=ends_at,
        status=Appointment.Status.CONFIRMED,
        customer_note=customer_note,
        service_name_snapshot=service.name,
        price_snapshot=service.price,
        duration_snapshot=service.duration_minutes,
        deposit_amount=0,
        deposit_status="not_required",
        payment_method=payment_method,
        payment_status=(
            Appointment.PaymentStatus.PAID
            if is_wallet
            else Appointment.PaymentStatus.PENDING
        ),
        payment_amount=amount_due,
        amount_paid=amount_due if is_wallet else 0,
        payment_deadline=None,
    )

    if is_wallet:
        wallet, _ = Wallet.objects.get_or_create(user=customer)
        wallet = Wallet.objects.select_for_update().get(pk=wallet.pk)

        if wallet.balance < amount_due:
            raise ValueError("موجودی کیف پول مشتری برای پرداخت کافی نیست.")

        wallet.balance -= amount_due
        wallet.save(update_fields=["balance", "updated_at"])

        WalletTransaction.objects.create(
            wallet=wallet,
            transaction_type=WalletTransaction.Type.PAYMENT,
            amount=amount_due,
            balance_after=wallet.balance,
            description=f"پرداخت نوبت شماره {appointment.pk} - ثبت توسط پرسنل",
            appointment=appointment,
            created_by=created_by,
        )

    return appointment


@transaction.atomic
def submit_booking_receipt(*, appointment_id, customer, receipt):
    appointment = Appointment.objects.select_for_update().filter(
        pk=appointment_id, customer=customer
    ).first()
    if appointment is None:
        raise LookupError("نوبت موردنظر پیدا نشد.")
    if appointment.payment_method != Appointment.PaymentMethod.CARD_TRANSFER:
        raise ValueError("این نوبت با کارت‌به‌کارت پرداخت نمی‌شود.")
    if appointment.payment_status != Appointment.PaymentStatus.PENDING:
        raise ValueError("وضعیت پرداخت این نوبت اجازه ارسال رسید جدید نمی‌دهد.")
    if appointment.payment_deadline is None or appointment.payment_deadline <= timezone.now():
        raise TimeoutError("مهلت ارسال رسید به پایان رسیده است.")
    if appointment.payment_attempts.filter(status=BookingPaymentAttempt.Status.PENDING).exists():
        raise ValueError("رسید قبلی هنوز توسط مدیر بررسی نشده است.")
    if appointment.receipt_attempts >= 3:
        raise ValueError("حداکثر تعداد ارسال رسید برای این نوبت استفاده شده است.")

    attempt_number = appointment.receipt_attempts + 1
    attempt = BookingPaymentAttempt.objects.create(
        appointment=appointment,
        attempt_number=attempt_number,
        receipt=receipt,
        expires_at=appointment.payment_deadline,
    )
    appointment.receipt_attempts = attempt_number
    appointment.payment_deadline = None
    appointment.save(update_fields=["receipt_attempts", "payment_deadline", "updated_at"])
    _schedule_booking_sms(
        event="receipt_submitted",
        recipient=appointment.barber,
        context={
            "customer_name": _sms_customer_name(appointment.customer),
            "service_name": appointment.service_name_snapshot,
            "appointment_datetime": format_jalali_datetime(appointment.starts_at),
            "amount": _format_sms_amount(appointment.payment_amount),
            "attempt_number": to_persian_digits(str(attempt.attempt_number)),
        },
        source_key=attempt.pk,
        message_type="payment",
    )
    return attempt


@transaction.atomic
def review_booking_payment(*, attempt_id, reviewer, action, rejection_reason=""):
    attempt = BookingPaymentAttempt.objects.select_for_update().select_related("appointment").get(pk=attempt_id)
    appointment = Appointment.objects.select_for_update().get(pk=attempt.appointment_id)
    if attempt.status != BookingPaymentAttempt.Status.PENDING:
        raise ValueError("این رسید قبلاً بررسی شده است.")
    if not attempt.receipt:
        raise ValueError("فایل رسید برای این درخواست موجود نیست.")
    if action not in ("approve", "reject"):
        raise ValueError("عملیات بررسی نامعتبر است.")
    if appointment.payment_status != Appointment.PaymentStatus.PENDING:
        raise ValueError("وضعیت پرداخت این نوبت قابل بررسی نیست.")
    if appointment.status not in ACTIVE_STATUSES:
        raise ValueError("این نوبت لغو شده یا در وضعیت قابل پرداخت نیست.")

    now = timezone.now()
    attempt.reviewed_by = reviewer
    attempt.reviewed_at = now
    if action == "approve":
        attempt.status = BookingPaymentAttempt.Status.APPROVED
        attempt.save(update_fields=["status", "reviewed_by", "reviewed_at"])
        appointment.amount_paid = appointment.payment_amount
        appointment.payment_status = Appointment.PaymentStatus.PAID
        appointment.payment_deadline = None
        if appointment.deposit_amount and appointment.amount_paid >= appointment.deposit_amount:
            appointment.deposit_status = "paid"
        if _booking_mode() == "instant":
            appointment.status = Appointment.Status.CONFIRMED
        appointment.save(update_fields=[
            "amount_paid", "payment_status", "payment_deadline", "deposit_status", "status", "updated_at"
        ])
        _schedule_booking_sms(
            event="receipt_approved",
            recipient=appointment.customer,
            context={
                "customer_name": _sms_customer_name(appointment.customer),
                "service_name": appointment.service_name_snapshot,
                "appointment_datetime": format_jalali_datetime(appointment.starts_at),
                "amount": _format_sms_amount(appointment.amount_paid),
            },
            source_key=attempt.pk,
            message_type="payment",
        )
        return attempt

    reason = (rejection_reason or "").strip()
    if not reason:
        raise ValueError("دلیل رد رسید الزامی است.")
    attempt.status = BookingPaymentAttempt.Status.REJECTED
    attempt.rejection_reason = reason
    attempt.save(update_fields=["status", "rejection_reason", "reviewed_by", "reviewed_at"])

    if attempt.attempt_number >= 3:
        appointment.payment_status = Appointment.PaymentStatus.FAILED
        appointment.status = Appointment.Status.CANCELLED
        appointment.cancelled_at = now
        appointment.cancelled_by = reviewer
        appointment.cancellation_reason = "رسید سوم پرداخت نیز رد شد؛ نوبت به‌صورت خودکار لغو شد."
        appointment.payment_deadline = None
        appointment.save(update_fields=[
            "payment_status", "status", "cancelled_at", "cancelled_by",
            "cancellation_reason", "payment_deadline", "updated_at"
        ])
    else:
        next_window = SECOND_RECEIPT_WINDOW if attempt.attempt_number == 1 else THIRD_RECEIPT_WINDOW
        appointment.payment_deadline = now + next_window
        appointment.save(update_fields=["payment_deadline", "updated_at"])
    _schedule_booking_sms(
        event="receipt_rejected",
        recipient=appointment.customer,
        context={
            "customer_name": _sms_customer_name(appointment.customer),
            "service_name": appointment.service_name_snapshot,
            "appointment_datetime": format_jalali_datetime(appointment.starts_at),
            "amount": _format_sms_amount(appointment.payment_amount),
            "reason": attempt.rejection_reason,
            "remaining_attempts": to_persian_digits(str(max(0, 3 - attempt.attempt_number))),
            "next_step": (
                "۲ فرصت دیگر برای ارسال رسید دارید؛ مهلت ارسال رسید بعدی ۳۰ دقیقه است."
                if attempt.attempt_number == 1
                else "۱ فرصت دیگر برای ارسال رسید دارید؛ مهلت ارسال رسید بعدی ۱۵ دقیقه است."
                if attempt.attempt_number == 2
                else "فرصت ارسال رسید به پایان رسیده و نوبت شما به‌صورت خودکار لغو شد."
            ),
        },
        source_key=attempt.pk,
        message_type="payment",
    )
    return attempt


@transaction.atomic
def reject_appointment(*, appointment_id, manager, reason):
    appointment = Appointment.objects.select_for_update().get(pk=appointment_id)
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("برای رد نوبت، وارد کردن دلیل الزامی است.")
    if appointment.status != Appointment.Status.PENDING:
        raise ValueError("فقط نوبت‌های در انتظار تأیید قابل رد هستند.")
    appointment.status = Appointment.Status.REJECTED
    appointment.manager_note = reason
    appointment.payment_deadline = None
    appointment.save(update_fields=["status", "manager_note", "payment_deadline", "updated_at"])
    _close_pending_payment_attempts(appointment, manager, "نوبت توسط مدیر رد شد و این رسید دیگر قابل بررسی نیست.")
    _refund_paid_amount(appointment, manager)
    _schedule_booking_sms(
        event="appointment_rejected",
        recipient=appointment.customer,
        context={
            "customer_name": _sms_customer_name(appointment.customer),
            "service_name": appointment.service_name_snapshot,
            "appointment_datetime": format_jalali_datetime(appointment.starts_at),
            "reason": appointment.manager_note,
        },
        source_key=appointment.pk,
        message_type="booking",
    )
    return appointment


@transaction.atomic
def approve_appointment(*, appointment_id, manager):
    appointment = Appointment.objects.select_for_update().get(pk=appointment_id)
    if appointment.status != Appointment.Status.PENDING:
        raise ValueError("فقط نوبت‌های در انتظار تأیید قابل تأیید هستند.")
    if appointment.payment_status not in (
        Appointment.PaymentStatus.PAID,
        Appointment.PaymentStatus.NOT_REQUIRED,
    ):
        raise ValueError("تا زمان تأیید پرداخت، امکان تأیید نوبت وجود ندارد.")
    appointment.status = Appointment.Status.CONFIRMED
    appointment.save(update_fields=["status", "updated_at"])
    return appointment


@transaction.atomic
def cancel_customer_appointment(*, appointment_id, customer):
    appointment = Appointment.objects.select_for_update().filter(pk=appointment_id, customer=customer).first()
    if appointment is None:
        raise LookupError("نوبت موردنظر پیدا نشد.")
    if appointment.status not in ACTIVE_STATUSES:
        raise ValueError("فقط نوبت‌های در انتظار تأیید یا تأییدشده قابل لغو هستند.")
    if appointment.starts_at < timezone.now() + CUSTOMER_CANCELLATION_LIMIT:
        raise PermissionError("لغو نوبت فقط تا ۳ ساعت قبل از شروع آن امکان‌پذیر است.")
    now = timezone.now()
    appointment.status = Appointment.Status.CANCELLED
    appointment.cancelled_at = now
    appointment.cancelled_by = customer
    appointment.cancellation_reason = "لغو توسط مشتری"
    appointment.save(update_fields=["status", "cancelled_at", "cancelled_by", "cancellation_reason", "updated_at"])
    _close_pending_payment_attempts(appointment, customer, "نوبت لغو شد و این رسید دیگر قابل بررسی نیست.")
    _refund_paid_amount(appointment, customer)
    _schedule_booking_sms(
        event="customer_cancelled",
        recipient=appointment.barber,
        context={
            "customer_name": _sms_customer_name(appointment.customer),
            "service_name": appointment.service_name_snapshot,
            "appointment_datetime": format_jalali_datetime(appointment.starts_at),
        },
        source_key=appointment.pk,
        message_type="booking",
    )
    return appointment


@transaction.atomic
def cancel_manager_appointment(*, appointment_id, manager, reason=""):
    appointment = Appointment.objects.select_for_update().filter(pk=appointment_id).first()
    if appointment is None:
        raise LookupError("نوبت موردنظر پیدا نشد.")
    if appointment.status not in ACTIVE_STATUSES:
        raise ValueError("این نوبت در وضعیت فعلی قابل لغو نیست.")
    now = timezone.now()
    appointment.status = Appointment.Status.CANCELLED
    appointment.cancelled_at = now
    appointment.cancelled_by = manager
    appointment.cancellation_reason = reason.strip() or "لغو توسط مدیر"
    appointment.payment_deadline = None
    appointment.save(update_fields=["status", "cancelled_at", "cancelled_by", "cancellation_reason", "payment_deadline", "updated_at"])
    _close_pending_payment_attempts(appointment, manager, "نوبت توسط مدیر لغو شد و این رسید دیگر قابل بررسی نیست.")
    _refund_paid_amount(appointment, manager)
    _schedule_booking_sms(
        event="manager_cancelled",
        recipient=appointment.customer,
        context={
            "customer_name": _sms_customer_name(appointment.customer),
            "service_name": appointment.service_name_snapshot,
            "appointment_datetime": format_jalali_datetime(appointment.starts_at),
            "reason": appointment.cancellation_reason,
        },
        source_key=appointment.pk,
        message_type="booking",
    )
    return appointment


@transaction.atomic
def expire_unpaid_booking(appointment_id):
    appointment = Appointment.objects.select_for_update().filter(pk=appointment_id).first()
    if not appointment or appointment.status not in ACTIVE_STATUSES:
        return False
    if appointment.payment_status != Appointment.PaymentStatus.PENDING:
        return False
    if not appointment.payment_deadline or appointment.payment_deadline > timezone.now():
        return False
    if appointment.payment_attempts.filter(status=BookingPaymentAttempt.Status.PENDING).exists():
        return False
    appointment.status = Appointment.Status.CANCELLED
    appointment.payment_status = Appointment.PaymentStatus.EXPIRED
    appointment.cancelled_at = timezone.now()
    appointment.cancelled_by = None
    appointment.cancellation_reason = "مهلت ارسال رسید پرداخت به پایان رسید."
    appointment.payment_deadline = None
    appointment.save(update_fields=[
        "status", "payment_status", "cancelled_at", "cancelled_by",
        "cancellation_reason", "payment_deadline", "updated_at"
    ])
    return True
