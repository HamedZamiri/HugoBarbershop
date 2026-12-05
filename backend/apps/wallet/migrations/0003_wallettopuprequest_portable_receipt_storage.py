import apps.wallet.models
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("wallet", "0002_wallettransaction_appointment")]
    operations = [
        migrations.AlterField(
            model_name="wallettopuprequest", name="receipt",
            field=models.ImageField(blank=True, null=True, storage=apps.wallet.models.private_receipt_storage, upload_to=apps.wallet.models.receipt_upload_path, validators=[apps.wallet.models.validate_receipt_image]),
        ),
    ]
