from django.db import migrations, models


def mark_existing_appointments_as_legacy(apps, schema_editor):
    Appointment = apps.get_model("bookings", "Appointment")
    Appointment.objects.all().update(
        payment_method="legacy",
        payment_status="not_required",
    )


class Migration(migrations.Migration):
    dependencies = [
        ("bookings", "0004_appointment_amount_refunded"),
    ]

    operations = [
        migrations.RunPython(
            mark_existing_appointments_as_legacy,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="appointment",
            name="payment_method",
            field=models.CharField(
                choices=[
                    ("wallet", "کیف پول"),
                    ("card_transfer", "کارت به کارت"),
                    ("gateway", "درگاه بانکی"),
                    ("legacy", "روش پرداخت ثبت‌نشده (نوبت قدیمی)"),
                ],
                default="wallet",
                max_length=20,
            ),
        ),
        migrations.AlterField(
            model_name="appointment",
            name="payment_status",
            field=models.CharField(
                choices=[
                    ("pending", "در انتظار پرداخت"),
                    ("paid", "پرداخت‌شده"),
                    ("failed", "ناموفق"),
                    ("expired", "مهلت پرداخت تمام‌شده"),
                    ("refunded", "بازپرداخت‌شده"),
                    ("not_required", "پرداخت برای این نوبت ثبت نشده"),
                ],
                db_index=True,
                default="pending",
                max_length=20,
            ),
        ),
    ]
