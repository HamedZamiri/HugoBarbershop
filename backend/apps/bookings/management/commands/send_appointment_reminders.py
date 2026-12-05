from datetime import timedelta
import uuid

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.bookings.models import Appointment
from apps.bookings.jalali_utils import format_jalali_datetime
from apps.bookings.services import _schedule_booking_sms, _sms_customer_name



class Command(BaseCommand):
    help = "Queue SMS reminders four hours before confirmed appointments."

    def handle(self, *args, **options):
        now = timezone.now()
        window_start = now + timedelta(hours=4)
        window_end = window_start + timedelta(minutes=5)
        appointments = Appointment.objects.filter(
            status=Appointment.Status.CONFIRMED,
            starts_at__gte=window_start,
            starts_at__lt=window_end,
        ).select_related("customer")

        count = 0
        for appointment in appointments.iterator():
            _schedule_booking_sms(
                event="reminder_4h",
                recipient=appointment.customer,
                context={
                    "customer_name": _sms_customer_name(appointment.customer),
                    "service_name": appointment.service_name_snapshot,
                    "appointment_datetime": format_jalali_datetime(appointment.starts_at),
                },
                source_key=appointment.pk,
                message_type="reminder",
            )
            count += 1

        self.stdout.write(self.style.SUCCESS(
            f"Processed {count} appointment reminder candidate(s)."
        ))