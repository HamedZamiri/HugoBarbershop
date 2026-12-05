import apps.bookings.models
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("bookings", "0002_appointment_cancellation_fields"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="appointment", name="payment_method",
            field=models.CharField(choices=[("wallet", "کیف پول"), ("card_transfer", "کارت به کارت"), ("gateway", "درگاه بانکی")], default="wallet", max_length=20),
        ),
        migrations.AddField(
            model_name="appointment", name="payment_status",
            field=models.CharField(choices=[("pending", "در انتظار پرداخت"), ("paid", "پرداخت‌شده"), ("failed", "ناموفق"), ("expired", "مهلت پرداخت تمام‌شده"), ("refunded", "بازپرداخت‌شده")], db_index=True, default="paid", max_length=20),
        ),
        migrations.AddField(model_name="appointment", name="payment_amount", field=models.PositiveBigIntegerField(default=0)),
        migrations.AddField(model_name="appointment", name="amount_paid", field=models.PositiveBigIntegerField(default=0)),
        migrations.AddField(model_name="appointment", name="payment_deadline", field=models.DateTimeField(blank=True, db_index=True, null=True)),
        migrations.AddField(model_name="appointment", name="receipt_attempts", field=models.PositiveSmallIntegerField(default=0)),
        migrations.CreateModel(
            name="BookingPaymentAttempt",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("attempt_number", models.PositiveSmallIntegerField()),
                ("receipt", models.ImageField(blank=True, null=True, storage=apps.bookings.models.booking_receipt_storage, upload_to=apps.bookings.models.booking_receipt_upload_path, validators=[apps.bookings.models.validate_booking_receipt])),
                ("status", models.CharField(choices=[("pending", "در انتظار بررسی"), ("approved", "تأییدشده"), ("rejected", "ردشده")], default="pending", max_length=20)),
                ("rejection_reason", models.TextField(blank=True)),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("expires_at", models.DateTimeField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("appointment", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="payment_attempts", to="bookings.appointment")),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="booking_payment_reviews", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="bookingpaymentattempt",
            constraint=models.UniqueConstraint(fields=("appointment", "attempt_number"), name="unique_booking_payment_attempt"),
        ),
    ]
