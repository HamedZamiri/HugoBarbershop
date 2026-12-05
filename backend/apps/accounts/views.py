import hashlib, secrets
import requests
from google.oauth2 import id_token
from google.auth.transport.requests import Request as GoogleRequest
from google.auth.exceptions import GoogleAuthError
from django.db import IntegrityError, transaction
from .serializers import RegisterSerializer
from datetime import timedelta
from django.conf import settings
from django.contrib.auth import authenticate
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.views import APIView
from rest_framework.throttling import ScopedRateThrottle
from PIL import Image, UnidentifiedImageError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken, BlacklistedToken

def revoke_user_refresh_tokens(user):
    for token in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=token)

from .models import User, OTPVerification
from apps.bookings.permissions import IsManager, IsManagerOnly
from .serializers import (LoginSerializer,OTPRequestSerializer,OTPVerifySerializer,UserSerializer,RegisterSerializer,ProfileUpdateSerializer,ChangePasswordSerializer,PasswordResetSerializer,GoogleSignInSerializer,)
from django.db.models import Q


def token_response(user, remember_me=False):
    lifetimes = {
        User.Role.CUSTOMER: (timedelta(days=1), timedelta(days=7)),
        User.Role.BARBER: (timedelta(hours=8), timedelta(days=1)),
        User.Role.MANAGER: (timedelta(hours=4), timedelta(hours=12)),
    }
    default_lifetime = (timedelta(hours=4), timedelta(hours=12))
    short_lifetime, long_lifetime = lifetimes.get(user.role, default_lifetime)
    refresh = RefreshToken.for_user(user)
    refresh.set_exp(lifetime=long_lifetime if remember_me else short_lifetime)
    return {"access": str(refresh.access_token), "refresh": str(refresh), "user": UserSerializer(user).data}


def customer_session_response(request, user, remember_me=False, status_code=status.HTTP_200_OK):
    """Issue a short-lived access token and keep refresh token in an HttpOnly cookie.

    Existing staff clients keep the legacy JSON refresh-token contract unless they
    explicitly request the customer cookie session.
    """
    tokens = token_response(user, remember_me=remember_me)
    response = Response({"access": tokens["access"], "user": tokens["user"]}, status=status_code)
    refresh_lifetime = tokens["refresh"]
    try:
        refresh = RefreshToken(refresh_lifetime)
        max_age = max(0, int((refresh["exp"] - timezone.now().timestamp())))
    except Exception:
        max_age = 86400
    response.set_cookie(
        "hugo_customer_refresh", refresh_lifetime, max_age=max_age,
        httponly=True, secure=not settings.DEBUG, samesite="Strict",
        path="/api/v1/auth/",
    )
    response["Cache-Control"] = "no-store"
    return response


def _customer_session_origin_allowed(request):
    origin = request.headers.get("Origin", "").rstrip("/")
    if not origin:
        return False
    same_origin = f"{request.scheme}://{request.get_host()}".rstrip("/")
    allowed = {value.rstrip("/") for value in getattr(settings, "CORS_ALLOWED_ORIGINS", [])}
    return origin == same_origin or origin in allowed


class CustomerTokenRefreshView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        if not _customer_session_origin_allowed(request):
            return Response({"detail": "مبدأ درخواست نشست معتبر نیست."}, status=status.HTTP_403_FORBIDDEN)
        raw = request.COOKIES.get("hugo_customer_refresh")
        if not raw:
            return Response({"detail": "نشست معتبر نیست؛ دوباره وارد شوید."}, status=status.HTTP_401_UNAUTHORIZED)
        try:
            refresh = RefreshToken(raw)
            user_id = refresh.get("user_id")
            user = User.objects.get(pk=user_id, is_active=True, role=User.Role.CUSTOMER)
            access = str(refresh.access_token)
        except Exception:
            response = Response({"detail": "نشست منقضی یا نامعتبر است."}, status=status.HTTP_401_UNAUTHORIZED)
            response.delete_cookie("hugo_customer_refresh", path="/api/v1/auth/")
            return response
        response = Response({"access": access, "user": UserSerializer(user, context={"request": request}).data})
        response["Cache-Control"] = "no-store"
        return response


class CustomerLogoutView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        if not _customer_session_origin_allowed(request):
            return Response({"detail": "مبدأ درخواست نشست معتبر نیست."}, status=status.HTTP_403_FORBIDDEN)
        raw = request.COOKIES.get("hugo_customer_refresh")
        if raw:
            try:
                RefreshToken(raw).blacklist()
            except Exception:
                pass
        response = Response({"detail": "با موفقیت خارج شدید."})
        response.delete_cookie("hugo_customer_refresh", path="/api/v1/auth/")
        response["Cache-Control"] = "no-store"
        return response


class PhonePasswordLoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        phone = serializer.validated_data["phone"]
        password = serializer.validated_data["password"]

        user = authenticate(
            request,
            phone=phone,
            password=password,
        )

        if not user or not user.is_active:
            return Response(
                {"detail": "شماره موبایل یا رمز عبور اشتباه است."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        remember_me = serializer.validated_data["remember_me"]
        if request.data.get("session_cookie") is True:
            if user.role != User.Role.CUSTOMER:
                return Response({"detail": "ورود کارکنان از پنل مشتری مجاز نیست."}, status=status.HTTP_403_FORBIDDEN)
            return customer_session_response(request, user, remember_me=remember_me)
        return Response(token_response(user, remember_me=remember_me))


class GoogleSignInView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "google_signin"

    def post(self, request):
        if not settings.GOOGLE_CLIENT_ID:
            return Response(
                {"detail": "Google Sign-In is not configured."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        serializer = GoogleSignInSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        credential = serializer.validated_data["credential"]

        try:
            claims = id_token.verify_oauth2_token(
                credential,
                GoogleRequest(),
                settings.GOOGLE_CLIENT_ID,
            )
        except requests.exceptions.RequestException:
            return Response(
                {"detail": "Google authentication service is temporarily unavailable."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except (ValueError, GoogleAuthError):
            return Response(
                {"detail": "Google credential is invalid or expired."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        google_sub = claims.get("sub")
        email = claims.get("email")
        if (
            not isinstance(google_sub, str)
            or not google_sub.strip()
            or not isinstance(email, str)
            or not email.strip()
            or claims.get("email_verified") is not True
        ):
            return Response(
                {"detail": "A verified Google email is required."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        email = email.strip().lower()
        user = User.objects.filter(google_sub=google_sub).first()

        if user:
            if user.role != User.Role.CUSTOMER:
                return Response(
                    {"detail": "Google Sign-In is only available to customers."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            if not user.is_active:
                return Response(
                    {"detail": "This account is inactive."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            if request.data.get("session_cookie") is True:
                return customer_session_response(request, user, remember_me=serializer.validated_data["remember_me"])
            return Response(token_response(user, remember_me=serializer.validated_data["remember_me"]))

        if User.objects.filter(email__iexact=email).exists():
            return Response(
                {
                    "detail": "An account already uses this email. Sign in with that account and link Google from your profile.",
                    "code": "google_account_link_required",
                },
                status=status.HTTP_409_CONFLICT,
            )

        try:
            with transaction.atomic():
                user = User.objects.create_user(
                    phone=None,
                    password=None,
                    email=email,
                    google_sub=google_sub,
                    email_verified=True,
                    first_name=(claims.get("given_name") or "")[:150],
                    last_name=(claims.get("family_name") or "")[:150],
                    role=User.Role.CUSTOMER,
                )
        except IntegrityError:
            user = User.objects.filter(google_sub=google_sub).first()
            if not user or user.role != User.Role.CUSTOMER or not user.is_active:
                return Response(
                    {"detail": "An account conflict occurred. Please sign in using your existing account."},
                    status=status.HTTP_409_CONFLICT,
                )

        if request.data.get("session_cookie") is True:
            return customer_session_response(request, user, remember_me=serializer.validated_data["remember_me"])
        return Response(token_response(user, remember_me=serializer.validated_data["remember_me"]))



class GoogleAccountLinkView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "google_link"

    def post(self, request):
        if not settings.GOOGLE_CLIENT_ID:
            return Response({"detail": "Google Sign-In is not configured."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        if request.user.role != User.Role.CUSTOMER:
            return Response({"detail": "Only customers can link Google accounts."}, status=status.HTTP_403_FORBIDDEN)

        serializer = GoogleSignInSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            claims = id_token.verify_oauth2_token(
                serializer.validated_data["credential"],
                GoogleRequest(),
                settings.GOOGLE_CLIENT_ID,
            )
        except requests.exceptions.RequestException:
            return Response(
                {"detail": "Google authentication service is temporarily unavailable."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except (ValueError, GoogleAuthError):
            return Response({"detail": "Google credential is invalid or expired."}, status=status.HTTP_401_UNAUTHORIZED)

        google_sub = claims.get("sub")
        email = claims.get("email")
        if (
            not isinstance(google_sub, str)
            or not google_sub.strip()
            or not isinstance(email, str)
            or not email.strip()
            or claims.get("email_verified") is not True
        ):
            return Response({"detail": "A verified Google email is required."}, status=status.HTTP_401_UNAUTHORIZED)

        email = email.strip().lower()

        try:
            with transaction.atomic():
                user = User.objects.select_for_update().get(pk=request.user.pk)

                if user.role != User.Role.CUSTOMER:
                    return Response({"detail": "Only customers can link Google accounts."}, status=status.HTTP_403_FORBIDDEN)

                if not user.is_active:
                    return Response({"detail": "This account is inactive."}, status=status.HTTP_403_FORBIDDEN)

                if user.google_sub and user.google_sub != google_sub:
                    return Response({"detail": "A different Google account is already linked."}, status=status.HTTP_409_CONFLICT)

                if User.objects.filter(google_sub=google_sub).exclude(pk=user.pk).exists():
                    return Response({"detail": "This Google account is already linked to another account."}, status=status.HTTP_409_CONFLICT)

                if user.email and user.email.strip().lower() != email:
                    return Response({"detail": "This account already has a different email. Change or remove it first."}, status=status.HTTP_409_CONFLICT)

                if User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists():
                    return Response({"detail": "This email is already used by another account."}, status=status.HTTP_409_CONFLICT)

                user.google_sub = google_sub
                user.email = email
                user.email_verified = True
                user.save(update_fields=["google_sub", "email", "email_verified"])

        except IntegrityError:
            return Response({"detail": "The Google account or email is already linked to another account."}, status=status.HTTP_409_CONFLICT)

        return Response({
            "detail": "Google account linked successfully.",
            "user": UserSerializer(user).data,
        })

class RequestOTPView(APIView):
    permission_classes = [AllowAny]

    def get_permissions(self):
        if self.request.data.get("purpose", "registration") == OTPVerification.Purpose.PHONE_CHANGE:
            return [IsAuthenticated()]
        return [AllowAny()]

    def post(self, request):
        serializer = OTPRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data["phone"]
        purpose = serializer.validated_data["purpose"]

        if purpose == OTPVerification.Purpose.REGISTRATION:
            if User.objects.filter(phone=phone).exists():
                return Response({"detail": "This phone is already registered."}, status=400)

        elif purpose == OTPVerification.Purpose.PASSWORD_RESET:
            user = User.objects.filter(phone=phone, is_active=True).first()
            if not user:
                return Response({"detail": "If the account exists, a verification code will be sent."}, status=202)

        elif purpose == OTPVerification.Purpose.PHONE_CHANGE:
            if User.objects.filter(phone=phone).exclude(pk=request.user.pk).exists():
                return Response({"detail": "This phone number is already in use."}, status=400)

        if not settings.DEBUG:
            return Response(
                {"detail": "SMS delivery is not configured yet."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        recent = OTPVerification.objects.filter(
            phone=phone,
            purpose=purpose,
            created_at__gte=timezone.now() - timedelta(minutes=1),
        ).count()
        if recent >= 3:
            return Response({"detail": "Please try again shortly."}, status=429)

        code = f"{secrets.randbelow(1000000):06d}"
        OTPVerification.objects.create(
            phone=phone,
            purpose=purpose,
            user=request.user if purpose == OTPVerification.Purpose.PHONE_CHANGE else None,
            code_hash=hashlib.sha256(code.encode()).hexdigest(),
            expires_at=timezone.now() + timedelta(seconds=settings.OTP_EXPIRY_SECONDS),
        )

        payload = {"detail": "Verification code created."}
        if settings.DEBUG and settings.OTP_DEBUG_SHOW_CODE:
            payload["debug_code"] = code
        return Response(payload, status=202)

class VerifyOTPView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        return Response(
            {"detail": "OTP login is disabled. Use the registration, password reset, or phone change flow."},
            status=status.HTTP_410_GONE,
        )

class PhoneChangeView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = OTPVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data["phone"]
        code = serializer.validated_data["code"]

        if phone == request.user.phone:
            return Response({"detail": "This is already your current phone number."}, status=400)

        try:
            with transaction.atomic():
                user = User.objects.select_for_update().get(pk=request.user.pk)
                if User.objects.filter(phone=phone).exclude(pk=user.pk).exists():
                    return Response({"detail": "This phone number is already in use."}, status=409)

                otp = OTPVerification.objects.select_for_update().filter(
                    phone=phone,
                    purpose=OTPVerification.Purpose.PHONE_CHANGE,
                    user=user,
                    consumed_at__isnull=True,
                ).order_by("-created_at").first()

                digest = hashlib.sha256(code.encode()).hexdigest()
                if (
                    not otp
                    or otp.expires_at <= timezone.now()
                    or otp.attempts >= 5
                    or not secrets.compare_digest(otp.code_hash, digest)
                ):
                    if otp and otp.attempts < 5:
                        otp.attempts += 1
                        otp.save(update_fields=["attempts"])
                    return Response(
                        {"detail": "Invalid or expired verification code."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                user.phone = phone
                user.phone_verified = True
                user.save(update_fields=["phone", "phone_verified"])

                otp.consumed_at = timezone.now()
                otp.save(update_fields=["consumed_at"])
                revoke_user_refresh_tokens(user)

        except IntegrityError:
            return Response({"detail": "This phone number is already in use."}, status=409)

        return Response({
            "detail": "Phone number changed successfully. Please sign in again.",
            "user": UserSerializer(user).data,
        })


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user, context={"request": request}).data)

    def patch(self, request):
        serializer = ProfileUpdateSerializer(
            request.user,
            data=request.data,
            partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response({
            "detail": "اطلاعات پروفایل با موفقیت به‌روزرسانی شد.",
            "user": UserSerializer(request.user, context={"request": request}).data
        })


class MeBarberPhotoView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def _response(self, request):
        user = request.user
        image_url = request.build_absolute_uri(user.profile_image.url) if user.profile_image else None
        return Response({
            "detail": "عکس پروفایل با موفقیت به‌روزرسانی شد.",
            "user": UserSerializer(user, context={"request": request}).data,
            "image_url": image_url,
        })

    def post(self, request):
        user = request.user
        if user.role not in (User.Role.BARBER, User.Role.MANAGER) and not user.is_superuser:
            return Response({"detail": "این امکان فقط برای آرایشگر فعال است."}, status=status.HTTP_403_FORBIDDEN)

        uploaded = request.FILES.get("image")
        if not uploaded:
            return Response({"detail": "فایل عکس ارسال نشده است."}, status=status.HTTP_400_BAD_REQUEST)
        if uploaded.size > 5 * 1024 * 1024:
            return Response({"detail": "حجم عکس نباید بیشتر از ۵ مگابایت باشد."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            image = Image.open(uploaded)
            image_format = image.format
            image.verify()
        except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError):
            return Response({"detail": "فایل تصویر معتبر نیست."}, status=status.HTTP_400_BAD_REQUEST)

        if image_format not in ("JPEG", "PNG", "WEBP"):
            return Response({"detail": "فرمت مجاز: JPG، PNG و WEBP."}, status=status.HTTP_400_BAD_REQUEST)

        uploaded.seek(0)
        old_name = user.profile_image.name if user.profile_image else None
        user.profile_image = uploaded
        user.save(update_fields=["profile_image"])
        if old_name and old_name != user.profile_image.name:
            user.profile_image.storage.delete(old_name)
        return self._response(request)

    def delete(self, request):
        user = request.user
        if user.role not in (User.Role.BARBER, User.Role.MANAGER) and not user.is_superuser:
            return Response({"detail": "این امکان فقط برای آرایشگر فعال است."}, status=status.HTTP_403_FORBIDDEN)
        if user.profile_image:
            user.profile_image.delete(save=True)
        return self._response(request)

class ManagerUserListView(APIView):
    permission_classes = [IsAuthenticated, IsManager]

    def get(self, request):
        from .serializers import ManagerUserSerializer
        from rest_framework.pagination import PageNumberPagination

        # آرایشگر فقط فهرست مشتری‌ها را می‌بیند.
        # مدیر و ادمین اصلی مشتری‌ها و آرایشگرها را می‌بینند.
        if request.user.is_superuser or request.user.role == User.Role.MANAGER:
            users = User.objects.filter(
                role__in=(User.Role.CUSTOMER, User.Role.BARBER)
            )
        else:
            users = User.objects.filter(role=User.Role.CUSTOMER)

        users = users.select_related("wallet").order_by("-date_joined")

        search = request.query_params.get("search", "").strip()
        if search:
            users = users.filter(
                Q(phone__icontains=search)
                | Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
            )

        paginator = PageNumberPagination()
        result_page = paginator.paginate_queryset(users, request)
        serializer = ManagerUserSerializer(result_page, many=True, context={"request": request})

        return paginator.get_paginated_response(serializer.data)


class ManagerUserDetailView(APIView):
    permission_classes = [IsAuthenticated, IsManager]

    def get(self, request, pk):
        from .serializers import ManagerUserSerializer

        users = User.objects.select_related("wallet").filter(
            pk=pk,
            is_superuser=False
        )

        if not (request.user.is_superuser or request.user.role == User.Role.MANAGER):
            users = users.filter(role=User.Role.CUSTOMER)
        else:
            users = users.filter(role__in=(User.Role.CUSTOMER, User.Role.BARBER))

        user = users.first()
        if not user:
            return Response(
                {"detail": "کاربر موردنظر پیدا نشد."},
                status=status.HTTP_404_NOT_FOUND
            )

        return Response(ManagerUserSerializer(user, context={"request": request}).data)
    def patch(self, request, pk):
        is_manager = request.user.is_superuser or request.user.role == User.Role.MANAGER
        is_self_barber = request.user.role == User.Role.BARBER and request.user.pk == pk

        if not (is_manager or is_self_barber):
            return Response(
                {"detail": "فقط مدیر یا صاحب پروفایل مجاز به ویرایش اطلاعات است."},
                status=status.HTTP_403_FORBIDDEN
            )

        user = User.objects.filter(
            pk=pk,
            role=User.Role.BARBER,
            is_superuser=False
        ).first()

        if not user:
            return Response(
                {"detail": "حساب آرایشگر پیدا نشد."},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = ProfileUpdateSerializer(user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        from .serializers import ManagerUserSerializer
        return Response({
            "detail": "اطلاعات پروفایل با موفقیت به‌روزرسانی شد.",
            "user": ManagerUserSerializer(user, context={"request": request}).data
        })


class ManagerUserStatusView(APIView):
    permission_classes = [IsAuthenticated, IsManagerOnly]

    def patch(self, request, pk):
        from .serializers import ManagerUserSerializer

        user = User.objects.filter(
            pk=pk,
            role=User.Role.CUSTOMER,
            is_superuser=False
        ).first()

        if not user:
            return Response(
                {"detail": "مشتری موردنظر پیدا نشد."},
                status=status.HTTP_404_NOT_FOUND
            )

        if "is_active" not in request.data:
            return Response(
                {"detail": "وضعیت جدید ارسال نشده است."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not isinstance(request.data["is_active"], bool):
            return Response(
                {"detail": "وضعیت باید true یا false باشد."},
                status=status.HTTP_400_BAD_REQUEST
            )

        user.is_active = request.data["is_active"]
        user.save(update_fields=["is_active"])

        return Response({
            "detail": "وضعیت مشتری با موفقیت تغییر کرد.",
            "user": ManagerUserSerializer(user, context={"request": request}).data
        })


class ManagerUserRoleView(APIView):
    permission_classes = [IsAuthenticated, IsManagerOnly]

    def patch(self, request, pk):
        from .serializers import ManagerUserSerializer

        new_role = request.data.get("role")

        if new_role not in (User.Role.CUSTOMER, User.Role.BARBER):
            return Response(
                {"detail": "نقش انتخاب‌شده معتبر نیست."},
                status=status.HTTP_400_BAD_REQUEST
            )

        with transaction.atomic():
            user = User.objects.select_for_update().filter(pk=pk).first()

            if not user or user.is_superuser:
                return Response(
                    {"detail": "کاربر موردنظر پیدا نشد یا قابل تغییر نیست."},
                    status=status.HTTP_404_NOT_FOUND
                )

            if user.role not in (User.Role.CUSTOMER, User.Role.BARBER):
                return Response(
                    {"detail": "تغییر نقش مدیران از این بخش مجاز نیست."},
                    status=status.HTTP_403_FORBIDDEN
                )

            user.role = new_role

            if new_role == User.Role.BARBER:
                user.is_staff = True
                user.save(update_fields=["role", "is_staff"])

                from .signals import grant_manager_permissions
                grant_manager_permissions(user)
            else:
                user.is_staff = False
                user.save(update_fields=["role", "is_staff"])

                # حذف مجوزهای عملیاتی مستقیم هنگام تبدیل آرایشگر به مشتری
                from django.contrib.auth.models import Permission

                staff_permissions = Permission.objects.filter(
                    content_type__app_label__in=(
                        "catalog", "scheduling", "bookings", "core", "wallet"
                    )
                ).exclude(
                    content_type__app_label="core",
                    content_type__model="sitesettings",
                )

                account_permissions = Permission.objects.filter(
                    content_type__app_label="accounts",
                    codename__in=("view_user", "change_user"),
                )

                user.user_permissions.remove(
                    *staff_permissions,
                    *account_permissions
                )

        return Response({
            "detail": "نقش کاربر با موفقیت تغییر کرد.",
            "user": ManagerUserSerializer(user, context={"request": request}).data
        })



class ManagerBarberDeactivateView(APIView):
    permission_classes = [IsAuthenticated, IsManagerOnly]

    def delete(self, request, pk):
        from .serializers import ManagerUserSerializer

        with transaction.atomic():
            user = User.objects.select_for_update().filter(
                pk=pk,
                role=User.Role.BARBER,
                is_superuser=False
            ).first()

            if not user:
                return Response(
                    {"detail": "حساب آرایشگر موردنظر پیدا نشد."},
                    status=status.HTTP_404_NOT_FOUND
                )

            user.is_active = False
            user.save(update_fields=["is_active"])

        return Response({
            "detail": "حساب آرایشگر غیرفعال شد. سوابق و اطلاعات او حفظ شده‌اند.",
            "user": ManagerUserSerializer(user, context={"request": request}).data
        })

    def patch(self, request, pk):
        from .serializers import ManagerUserSerializer

        with transaction.atomic():
            user = User.objects.select_for_update().filter(
                pk=pk,
                role=User.Role.BARBER,
                is_superuser=False
            ).first()

            if not user:
                return Response(
                    {"detail": "حساب آرایشگر موردنظر پیدا نشد."},
                    status=status.HTTP_404_NOT_FOUND
                )

            user.is_active = True
            user.save(update_fields=["is_active"])

        return Response({
            "detail": "حساب آرایشگر با موفقیت فعال شد.",
            "user": ManagerUserSerializer(user, context={"request": request}).data
        })




class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data
        phone = data["phone"]
        code = data["code"]

        with transaction.atomic():
            if User.objects.filter(phone=phone).exists():
                return Response(
                    {"detail": "این شماره موبایل قبلاً ثبت‌نام کرده است."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            otp = OTPVerification.objects.select_for_update().filter(
                phone=phone,
                purpose=OTPVerification.Purpose.REGISTRATION,
                consumed_at__isnull=True
            ).order_by("-created_at").first()

            digest = hashlib.sha256(code.encode()).hexdigest()

            if (
                not otp
                or otp.expires_at <= timezone.now()
                or otp.attempts >= 5
                or not secrets.compare_digest(otp.code_hash, digest)
            ):
                if otp:
                    otp.attempts += 1
                    otp.save(update_fields=["attempts"])

                return Response(
                    {"detail": "کد تأیید نامعتبر یا منقضی شده است."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            user = User.objects.create_user(
                phone=phone,
                password=data["password"],
                first_name=data["first_name"],
                last_name=data["last_name"],
                role=User.Role.CUSTOMER,
                phone_verified=True,
            )

            otp.consumed_at = timezone.now()
            otp.save(update_fields=["consumed_at"])

        if request.data.get("session_cookie") is True:
            return customer_session_response(request, user, status_code=status.HTTP_201_CREATED)
        return Response(token_response(user), status=status.HTTP_201_CREATED)


class PasswordResetView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = PasswordResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        with transaction.atomic():
            user = User.objects.select_for_update().filter(
                phone=data["phone"],
                is_active=True,
            ).first()

            otp = OTPVerification.objects.select_for_update().filter(
                phone=data["phone"],
                purpose=OTPVerification.Purpose.PASSWORD_RESET,
                consumed_at__isnull=True,
            ).order_by("-created_at").first()

            digest = hashlib.sha256(data["code"].encode()).hexdigest()
            if (
                not user
                or not otp
                or otp.expires_at <= timezone.now()
                or otp.attempts >= 5
                or not secrets.compare_digest(otp.code_hash, digest)
            ):
                if otp and otp.attempts < 5:
                    otp.attempts += 1
                    otp.save(update_fields=["attempts"])
                return Response(
                    {"detail": "Invalid or expired verification code."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            user.set_password(data["new_password"])
            user.save(update_fields=["password"])
            revoke_user_refresh_tokens(user)

            otp.consumed_at = timezone.now()
            otp.save(update_fields=["consumed_at"])

        return Response({"detail": "Password reset successful."})

class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ChangePasswordSerializer(
            data=request.data,
            context={"request": request}
        )
        serializer.is_valid(raise_exception=True)

        request.user.set_password(
            serializer.validated_data["new_password"]
        )
        request.user.save(update_fields=["password"])
        revoke_user_refresh_tokens(request.user)

        return Response({
            "detail": "رمز عبور با موفقیت تغییر کرد."
        })

class ManagerBarberPhotoView(APIView):
    permission_classes = [IsAuthenticated, IsManagerOnly]
    parser_classes = [MultiPartParser, FormParser]

    def _response(self, request, barber):
        image_url = (
            request.build_absolute_uri(barber.profile_image.url)
            if barber.profile_image else None
        )
        return Response({
            "detail": "عکس آرایشگر با موفقیت به‌روزرسانی شد.",
            "id": barber.pk,
            "image_url": image_url,
        })

    def post(self, request, pk):
        barber = User.objects.filter(
            pk=pk, role=User.Role.BARBER, is_superuser=False
        ).first()
        if not barber:
            return Response({"detail": "حساب آرایشگر پیدا نشد."}, status=status.HTTP_404_NOT_FOUND)

        uploaded = request.FILES.get("image")
        if not uploaded:
            return Response({"detail": "فایل عکس ارسال نشده است."}, status=status.HTTP_400_BAD_REQUEST)

        if uploaded.size > 5 * 1024 * 1024:
            return Response({"detail": "حجم عکس نباید بیشتر از ۵ مگابایت باشد."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            image = Image.open(uploaded)
            image_format = image.format
            image.verify()
        except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError):
            return Response({"detail": "فایل تصویر معتبر نیست."}, status=status.HTTP_400_BAD_REQUEST)

        if image_format not in ("JPEG", "PNG", "WEBP"):
            return Response({"detail": "فرمت مجاز: JPG، PNG و WEBP."}, status=status.HTTP_400_BAD_REQUEST)

        uploaded.seek(0)
        old_name = barber.profile_image.name if barber.profile_image else None
        barber.profile_image = uploaded
        barber.save(update_fields=["profile_image"])

        if old_name and old_name != barber.profile_image.name:
            barber.profile_image.storage.delete(old_name)

        return self._response(request, barber)

    def delete(self, request, pk):
        barber = User.objects.filter(
            pk=pk, role=User.Role.BARBER, is_superuser=False
        ).first()
        if not barber:
            return Response({"detail": "حساب آرایشگر پیدا نشد."}, status=status.HTTP_404_NOT_FOUND)

        if barber.profile_image:
            barber.profile_image.delete(save=True)

        return self._response(request, barber)
