from django.conf import settings
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.db.models import Q

class UserManager(BaseUserManager):
    use_in_migrations = True
    def _create_user(self, phone=None, password=None, **extra_fields):
        user = self.model(phone=phone, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user
    def create_user(self, phone=None, password=None, **extra_fields):
        role = extra_fields.get("role", User.Role.CUSTOMER)
        if role in (User.Role.MANAGER, User.Role.BARBER) and not phone:
            raise ValueError("Phone is required for staff accounts")
        if role in (User.Role.MANAGER, User.Role.BARBER):
            extra_fields["is_staff"] = True
        else:
            extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        user = self._create_user(phone, password, **extra_fields)
        if role in (User.Role.MANAGER, User.Role.BARBER):
            from .signals import grant_manager_permissions
            grant_manager_permissions(user)
        return user
    def create_superuser(self, phone, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", User.Role.MANAGER)
        return self._create_user(phone, password, **extra_fields)

class User(AbstractUser):
    class Role(models.TextChoices):
        CUSTOMER = "customer", "مشتری"
        MANAGER = "manager", "مدیر"
        BARBER = "barber", "آرایشگر"
    username = None
    phone = models.CharField(max_length=13, unique=True, null=True, blank=True)
    google_sub = models.CharField(max_length=255, unique=True, null=True, blank=True)
    phone_verified = models.BooleanField(default=False)
    email_verified = models.BooleanField(default=False)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    profile_image = models.ImageField(upload_to="barbers/", blank=True, null=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CUSTOMER)
    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = []
    objects = UserManager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["email"],
                condition=~Q(email=""),
                name="accounts_unique_nonempty_email",
            ),
        ]

    def __str__(self):
        return self.phone or self.email or f"User #{self.pk}"

class OTPVerification(models.Model):
    class Purpose(models.TextChoices):
        REGISTRATION = "registration", "Registration"
        PASSWORD_RESET = "password_reset", "Password reset"
        PHONE_CHANGE = "phone_change", "Phone change"

    phone = models.CharField(max_length=13, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name='otp_verifications')
    purpose = models.CharField(max_length=20, choices=Purpose.choices, default=Purpose.REGISTRATION)
    code_hash = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    consumed_at = models.DateTimeField(null=True, blank=True)
    class Meta:
        ordering = ["-created_at"]
