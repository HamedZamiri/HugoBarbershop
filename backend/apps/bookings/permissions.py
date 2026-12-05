
from rest_framework.permissions import BasePermission


def is_manager_user(user):
    return bool(
        user
        and user.is_authenticated
        and (
            user.is_superuser
            or getattr(user, "role", "") in ("manager", "barber")
        )
    )


def is_manager_only_user(user):
    return bool(
        user
        and user.is_authenticated
        and (
            user.is_superuser
            or getattr(user, "role", "") == "manager"
        )
    )


class IsManager(BasePermission):
    message = "فقط مدیر، آرایشگر یا ادمین اصلی مجاز به انجام این عملیات است."

    def has_permission(self, request, view):
        return is_manager_user(request.user)


class IsManagerOnly(BasePermission):
    message = "فقط مدیر یا ادمین اصلی مجاز به انجام این عملیات است."

    def has_permission(self, request, view):
        return is_manager_only_user(request.user)


class IsSuperuser(BasePermission):
    message = "فقط ادمین اصلی مجاز به انجام این عملیات است."

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_superuser
        )


class IsCustomer(BasePermission):
    message = "این عملیات فقط برای حساب مشتری مجاز است."

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and getattr(request.user, "role", "") == "customer"
            and request.user.is_active
        )
