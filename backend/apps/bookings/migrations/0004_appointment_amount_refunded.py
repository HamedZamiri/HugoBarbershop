from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("bookings", "0003_appointment_payment_and_bookingpaymentattempt")]
    operations = [
        migrations.AddField(
            model_name="appointment", name="amount_refunded",
            field=models.PositiveBigIntegerField(default=0),
        ),
    ]
