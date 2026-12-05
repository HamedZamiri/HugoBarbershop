from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.bookings.models import Appointment
from apps.bookings.services import expire_unpaid_booking


class Command(BaseCommand):
    help = "Cancel unpaid appointments after their receipt submission deadline."

    def handle(self, *args, **options):
        now = timezone.now()
        ids = list(Appointment.objects.filter(
            status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED],
            payment_status=Appointment.PaymentStatus.PENDING,
            payment_deadline__lte=now,
        ).values_list("id", flat=True))
        expired = sum(1 for appointment_id in ids if expire_unpaid_booking(appointment_id))
        self.stdout.write(self.style.SUCCESS(f"Expired {expired} unpaid booking(s)."))
