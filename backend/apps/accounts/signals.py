
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db.models.signals import post_migrate
from django.dispatch import receiver


MANAGER_APP_LABELS = ("catalog", "scheduling", "bookings", "core", "wallet")


def grant_manager_permissions(user):
    if not user or user.is_superuser or user.role not in ("manager", "barber"):
        return

    # تمام مجوزهای عملیاتی، به جز تنظیمات حساس سایت
    permissions = Permission.objects.filter(
        content_type__app_label__in=MANAGER_APP_LABELS
    ).exclude(
        content_type__app_label="core",
        content_type__model="sitesettings",
    )

    # دسترسی مشاهده و ویرایش کاربران
    user_admin_permissions = Permission.objects.filter(
        content_type__app_label="accounts",
        codename__in=("view_user", "change_user"),
    )

    # حذف مجوزهای تنظیمات سایت از مدیر و آرایشگر عادی
    sensitive_permissions = Permission.objects.filter(
        content_type__app_label="core",
        content_type__model="sitesettings",
    )
    user.user_permissions.remove(*sensitive_permissions)

    user.is_staff = True
    user.save(update_fields=["is_staff"])

    user.user_permissions.add(*permissions, *user_admin_permissions)


@receiver(post_migrate)
def ensure_manager_and_barber_admin_access(sender, **kwargs):
    if sender.label != "wallet":
        return

    User = get_user_model()

    for user in User.objects.filter(
        role__in=("manager", "barber"),
        is_superuser=False,
    ):
        grant_manager_permissions(user)
