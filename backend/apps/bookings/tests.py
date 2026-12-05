from datetime import datetime, time, timedelta

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.bookings.models import Appointment
from apps.bookings.permissions import IsManager
from apps.bookings.services import approve_appointment, create_appointment
from apps.catalog.models import Service
from apps.core.models import SiteSettings
from apps.scheduling.models import BusinessHours


class BookingPaymentAndSchedulingTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            phone="09120000001", password="StrongPassword123!"
        )
        self.manager = User.objects.create_user(
            phone="09120000002", password="StrongPassword123!",
            role=User.Role.MANAGER,
        )
        self.barber = User.objects.create_user(phone='09120000003', password='StrongPassword123!', role=User.Role.BARBER)
        self.service = Service.objects.create(
            name="Haircut", price=200000, duration_minutes=30, is_active=True
        )
        self.settings = SiteSettings.objects.create(
            booking_mode=SiteSettings.BookingMode.APPROVAL,
            deposit_mode=SiteSettings.DepositMode.REQUIRED,
            deposit_fraction="0.2500",
        )
        self.future_date = timezone.localtime(
            timezone.now() + timedelta(days=2)
        ).date()
        BusinessHours.objects.create(
            weekday=self.future_date.weekday(),
            is_open=True,
            opens_at=time(8, 0),
            closes_at=time(20, 0),
            break_starts_at=time(13, 0),
            break_ends_at=time(14, 0),
        )

    def at(self, hour, minute=0):
        local_dt = datetime.combine(self.future_date, time(hour, minute))
        return timezone.make_aware(local_dt, timezone.get_current_timezone())

    def test_full_payment_remains_allowed_when_deposit_is_required(self):
        appointment = create_appointment(
            customer=self.customer,
            service=self.service,
            barber=self.barber,
            starts_at=self.at(10),
            payment_method=Appointment.PaymentMethod.CARD_TRANSFER,
            payment_option="full",
        )
        self.assertEqual(appointment.payment_amount, self.service.price)
        self.assertEqual(appointment.payment_status, Appointment.PaymentStatus.PENDING)

    def test_booking_outside_business_hours_is_rejected_by_service(self):
        with self.assertRaisesMessage(ValueError, "خارج از ساعت کاری"):
            create_appointment(
                customer=self.customer,
                service=self.service,
                barber=self.barber,
            starts_at=self.at(7),
                payment_method=Appointment.PaymentMethod.CARD_TRANSFER,
            )

    def test_booking_during_break_is_rejected_by_service(self):
        with self.assertRaisesMessage(ValueError, "ساعت استراحت"):
            create_appointment(
                customer=self.customer,
                service=self.service,
                barber=self.barber,
            starts_at=self.at(13, 15),
                payment_method=Appointment.PaymentMethod.CARD_TRANSFER,
            )

    def test_legacy_appointment_can_be_approved_without_new_payment(self):
        appointment = Appointment.objects.create(
            customer=self.customer,
            service=self.service,
            starts_at=self.at(10),
            ends_at=self.at(10, 30),
            service_name_snapshot=self.service.name,
            price_snapshot=self.service.price,
            duration_snapshot=self.service.duration_minutes,
            payment_method=Appointment.PaymentMethod.LEGACY,
            payment_status=Appointment.PaymentStatus.NOT_REQUIRED,
        )
        self.assertEqual(appointment.remaining_amount, 0)
        approved = approve_appointment(
            appointment_id=appointment.pk,
            manager=self.manager,
        )
        self.assertEqual(approved.status, Appointment.Status.CONFIRMED)

    def test_barber_has_manager_permission(self):
        barber = User.objects.create_user(
            phone="09120000004", password="StrongPassword123!",
            role=User.Role.BARBER,
        )

        class Request:
            user = barber

        self.assertTrue(barber.is_staff)
        self.assertTrue(
            barber.user_permissions.filter(
                content_type__app_label="bookings",
                codename="change_appointment",
            ).exists()
        )
        self.assertTrue(IsManager().has_permission(Request(), None))




from unittest.mock import patch

from django.core.management import call_command

from apps.bookings.models import BookingPaymentAttempt


class BookingReceiptCleanupTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            phone="09120000011",
            password="StrongPassword123!",
        )
        self.manager = User.objects.create_user(
            phone="09120000012",
            password="StrongPassword123!",
            role=User.Role.MANAGER,
        )
        self.service = Service.objects.create(
            name="Test Haircut",
            price=200000,
            duration_minutes=30,
            is_active=True,
        )

        now = timezone.now()

        self.appointment = Appointment.objects.create(
            customer=self.customer,
            service=self.service,
            starts_at=now + timedelta(days=2),
            ends_at=now + timedelta(days=2, minutes=30),
            service_name_snapshot=self.service.name,
            price_snapshot=self.service.price,
            duration_snapshot=self.service.duration_minutes,
            payment_method=Appointment.PaymentMethod.CARD_TRANSFER,
            payment_status=Appointment.PaymentStatus.PENDING,
            payment_amount=50000,
        )

    def create_attempt(self, number, status, reviewed_at, receipt_name):
        return BookingPaymentAttempt.objects.create(
            appointment=self.appointment,
            attempt_number=number,
            status=status,
            reviewed_at=reviewed_at,
            expires_at=timezone.now() + timedelta(days=1),
            receipt=receipt_name,
        )

    def test_cleanup_deletes_only_reviewed_receipts_older_than_seven_days(self):
        now = timezone.now()

        old_receipt = self.create_attempt(
            1,
            BookingPaymentAttempt.Status.APPROVED,
            now - timedelta(days=8),
            "bookings/receipts/old-test.jpg",
        )

        recent_receipt = self.create_attempt(
            2,
            BookingPaymentAttempt.Status.REJECTED,
            now - timedelta(days=3),
            "bookings/receipts/recent-test.jpg",
        )

        pending_receipt = self.create_attempt(
            3,
            BookingPaymentAttempt.Status.PENDING,
            None,
            "bookings/receipts/pending-test.jpg",
        )

        storage = BookingPaymentAttempt._meta.get_field("receipt").storage

        with patch.object(storage, "delete") as mocked_delete:
            call_command("delete_expired_booking_receipts")

        old_receipt.refresh_from_db()
        recent_receipt.refresh_from_db()
        pending_receipt.refresh_from_db()

        self.assertFalse(old_receipt.receipt)
        self.assertEqual(
            recent_receipt.receipt.name,
            "bookings/receipts/recent-test.jpg",
        )
        self.assertEqual(
            pending_receipt.receipt.name,
            "bookings/receipts/pending-test.jpg",
        )

        mocked_delete.assert_called_once_with(
            "bookings/receipts/old-test.jpg"
        )

