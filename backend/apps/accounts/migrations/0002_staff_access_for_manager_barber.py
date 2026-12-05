from django.db import migrations


def grant_staff_access_to_managers_and_barbers(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    User.objects.filter(role__in=("manager", "barber")).update(is_staff=True)


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(
            grant_staff_access_to_managers_and_barbers,
            migrations.RunPython.noop,
        ),
    ]
