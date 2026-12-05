from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.bookings.models import BookingPaymentAttempt


class Command(BaseCommand):
    help = "Delete booking payment receipts seven days after manager review."

    def handle(self, *args, **options):
        cutoff = timezone.now() - timedelta(days=7)
        queryset = BookingPaymentAttempt.objects.filter(
            status__in=[BookingPaymentAttempt.Status.APPROVED, BookingPaymentAttempt.Status.REJECTED],
            reviewed_at__lte=cutoff,
            receipt__isnull=False,
        ).exclude(receipt="")
        deleted = 0
        for attempt in queryset.iterator():
            if attempt.receipt:
                attempt.receipt.delete(save=False)
                attempt.receipt = None
                attempt.save(update_fields=["receipt"])
                deleted += 1
        self.stdout.write(self.style.SUCCESS(f"Deleted {deleted} expired booking receipt image(s)."))
