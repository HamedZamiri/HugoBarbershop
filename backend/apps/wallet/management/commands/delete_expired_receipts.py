
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.wallet.models import WalletTopUpRequest


class Command(BaseCommand):
    help = "Delete wallet top-up receipts seven days after review."

    def handle(self, *args, **options):
        cutoff = timezone.now() - timedelta(days=7)

        queryset = WalletTopUpRequest.objects.filter(
            status__in=[
                WalletTopUpRequest.Status.APPROVED,
                WalletTopUpRequest.Status.REJECTED,
            ],
            reviewed_at__lte=cutoff,
        ).exclude(receipt="")

        deleted = 0

        for topup in queryset.iterator():
            if topup.receipt:
                topup.receipt.delete(save=False)
                topup.receipt = None
                topup.save(update_fields=["receipt"])
                deleted += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Deleted {deleted} expired wallet receipt image(s)."
            )
        )
