from rest_framework import serializers
from .phone import normalize_iran_phone
from .models import User

class PhoneField(serializers.CharField):
    def to_internal_value(self, data):
        try:
            return normalize_iran_phone(data)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

class LoginSerializer(serializers.Serializer):
    phone = PhoneField()
    password = serializers.CharField(write_only=True)
    remember_me = serializers.BooleanField(required=False, default=False)

class GoogleSignInSerializer(serializers.Serializer):
    credential = serializers.CharField(write_only=True, trim_whitespace=True, max_length=8192)
    remember_me = serializers.BooleanField(required=False, default=False)

class OTPRequestSerializer(serializers.Serializer):
    phone = PhoneField()
    purpose = serializers.ChoiceField(choices=[
        ('registration', 'Registration'),
        ('password_reset', 'Password reset'),
        ('phone_change', 'Phone change'),
    ], default='registration')

class OTPVerifySerializer(serializers.Serializer):
    phone = PhoneField()
    code = serializers.RegexField(r"^\d{6}$")

class UserSerializer(serializers.ModelSerializer):
    wallet_balance = serializers.SerializerMethodField()
    profile_image_url = serializers.SerializerMethodField()

    def get_wallet_balance(self, obj):
        wallet = getattr(obj, 'wallet', None)
        return wallet.balance if wallet else 0

    def get_profile_image_url(self, obj):
        if not obj.profile_image:
            return None
        request = self.context.get("request")
        url = obj.profile_image.url
        return request.build_absolute_uri(url) if request else url

    class Meta:
        model = User
        fields = ["id", "phone", "phone_verified", "email_verified", "first_name", "last_name", "role", "wallet_balance", "profile_image_url", "date_joined"]
        read_only_fields = ["id", "phone", "role", "wallet_balance", "profile_image_url", "date_joined"]
class ManagerUserSerializer(serializers.ModelSerializer):
    wallet_balance = serializers.SerializerMethodField()
    profile_image_url = serializers.SerializerMethodField()

    def get_profile_image_url(self, obj):
        if not obj.profile_image:
            return None
        request = self.context.get("request")
        url = obj.profile_image.url
        return request.build_absolute_uri(url) if request else url

    def get_wallet_balance(self, obj):
        wallet = getattr(obj, 'wallet', None)
        return wallet.balance if wallet else 0
    class Meta:
        model = User
        fields = [
            "id",
            "phone",
            "phone_verified",
            "first_name",
            "last_name",
            "role",
            "is_active",
            "date_joined",
            "wallet_balance",
            "profile_image_url",
        ]
        read_only_fields = [
            "id",
            "phone",
            "phone_verified",
            "first_name",
            "last_name",
            "role",
            "date_joined",
        ]

from django.contrib.auth.password_validation import validate_password


class RegisterSerializer(serializers.Serializer):
    phone = PhoneField()
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    code = serializers.RegexField(r"^\d{6}$")

    def validate_first_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("نام الزامی است.")
        return value

    def validate_last_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("نام خانوادگی الزامی است.")
        return value

    def validate_password(self, value):
        validate_password(value)
        return value


class ProfileUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["first_name", "last_name"]


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False
    )
    new_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False
    )

    def validate_current_password(self, value):
        user = self.context["request"].user

        if not user.check_password(value):
            raise serializers.ValidationError(
                "رمز عبور فعلی اشتباه است."
            )

        return value

    def validate_new_password(self, value):
        user = self.context["request"].user
        validate_password(value, user=user)
        return value

class PasswordResetSerializer(serializers.Serializer):
    phone = PhoneField()
    code = serializers.RegexField(r"^\d{6}$")
    new_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False
    )

    def validate_new_password(self, value):
        validate_password(value)
        return value

class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False
    )
    new_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False
    )

    def validate_current_password(self, value):
        user = self.context["request"].user

        if not user.check_password(value):
            raise serializers.ValidationError(
                "رمز عبور فعلی اشتباه است."
            )

        return value

    def validate_new_password(self, value):
        user = self.context["request"].user
        validate_password(value, user=user)
        return value
