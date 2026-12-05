import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial")]
    operations = [
        migrations.AlterField(
            model_name="sitesettings", name="deposit_fraction",
            field=models.DecimalField(decimal_places=4, default=0.3333, max_digits=5, validators=[django.core.validators.MinValueValidator(0.0001), django.core.validators.MaxValueValidator(1)]),
        ),
    ]
