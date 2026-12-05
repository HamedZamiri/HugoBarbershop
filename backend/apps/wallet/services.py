
from django.db import transaction
from django.utils import timezone

from .models import Wallet, WalletTransaction, WalletTopUpRequest


@transaction.atomic
def approve_topup_request(request_id, reviewer):
    topup = WalletTopUpRequest.objects.select_for_update().get(
        pk=request_id
    )

    if topup.status != WalletTopUpRequest.Status.PENDING:
        raise ValueError("این درخواست قبلاً بررسی شده است.")

    if topup.payment_method != WalletTopUpRequest.PaymentMethod.CARD_TRANSFER:
        raise ValueError("این روش پرداخت فعلاً فعال نیست.")

    if not topup.receipt:
        raise ValueError("رسید پرداخت برای این درخواست ثبت نشده است.")

    if WalletTransaction.objects.filter(top_up_request=topup).exists():
        raise ValueError("برای این درخواست قبلاً تراکنش ثبت شده است.")

    wallet, _ = Wallet.objects.get_or_create(user=topup.user)

    wallet = Wallet.objects.select_for_update().get(pk=wallet.pk)

    wallet.balance += topup.amount
    wallet.save(update_fields=["balance", "updated_at"])

    WalletTransaction.objects.create(
        wallet=wallet,
        transaction_type=WalletTransaction.Type.TOP_UP,
        amount=topup.amount,
        balance_after=wallet.balance,
        description=f"شارژ کیف پول از طریق کارت به کارت - درخواست {topup.pk}",
        top_up_request=topup,
        created_by=reviewer,
    )

    topup.status = WalletTopUpRequest.Status.APPROVED
    topup.reviewed_by = reviewer
    topup.reviewed_at = timezone.now()
    topup.save(
        update_fields=["status", "reviewed_by", "reviewed_at"]
    )

    return topup


@transaction.atomic
def reject_topup_request(request_id, reviewer, reason):
    reason = (reason or "").strip()

    if not reason:
        raise ValueError("دلیل رد درخواست الزامی است.")

    topup = WalletTopUpRequest.objects.select_for_update().get(
        pk=request_id
    )

    if topup.status != WalletTopUpRequest.Status.PENDING:
        raise ValueError("این درخواست قبلاً بررسی شده است.")

    topup.status = WalletTopUpRequest.Status.REJECTED
    topup.rejection_reason = reason
    topup.reviewed_by = reviewer
    topup.reviewed_at = timezone.now()

    topup.save(
        update_fields=[
            "status",
            "rejection_reason",
            "reviewed_by",
            "reviewed_at",
        ]
    )

    return topup
