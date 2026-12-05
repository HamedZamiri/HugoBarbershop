import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [
        ("wallet", "0001_initial"),
        ("bookings", "0004_appointment_amount_refunded"),
    ]
    operations = [
        migrations.AddField(
            model_name="wallettransaction", name="appointment",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="wallet_transactions", to="bookings.appointment"),
        ),
        migrations.AddConstraint(
            model_name="wallettransaction",
            constraint=models.UniqueConstraint(fields=("appointment",), condition=Q(appointment__isnull=False, transaction_type="payment"), name="unique_appointment_wallet_payment"),
        ),
        migrations.AddConstraint(
            model_name="wallettransaction",
            constraint=models.UniqueConstraint(fields=("appointment",), condition=Q(appointment__isnull=False, transaction_type="refund"), name="unique_appointment_wallet_refund"),
        ),
    ]
