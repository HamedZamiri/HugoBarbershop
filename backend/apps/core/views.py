import re
import string
import calendar
from datetime import date, datetime, time, timedelta
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.utils import timezone
from decimal import Decimal
from apps.core.models import SiteSettings
from apps.core.models import AmootSMSSettings, SMSDeliveryLog
from apps.core.payment_crypto import encrypt_credentials, decrypt_credentials
from apps.core.amoot_sms import account_status, send_simple, get_delivery, AmootSMSAPIError
from rest_framework import serializers
def normalize_iranian_mobile(value):
    import re
    value = re.sub(r'[\s\-()]', '', str(value or '').strip())
    if value.startswith('+'):
        value = value[1:]
    if value.startswith('0098'):
        value = '0' + value[4:]
    elif value.startswith('98'):
        value = '0' + value[2:]
    elif len(value) == 10 and value.startswith('9'):
        value = '0' + value
    return value if re.fullmatch(r'09\d{9}', value) else ''


class PublicSettingsView(APIView):
    permission_classes = [AllowAny]
    def get(self, request):
        obj = SiteSettings.objects.first()
        return Response({
            "salon_name": obj.salon_name if obj else "Hugo Barbershop",
            "timezone": settings.TIME_ZONE,
            "booking_mode": obj.booking_mode if obj else settings.BOOKING_MODE,
            "deposit_mode": obj.deposit_mode if obj else settings.DEPOSIT_MODE,
            "deposit_fraction": float(obj.deposit_fraction) if obj else float(settings.DEPOSIT_FRACTION),
            "gateway_enabled": False,
        })

from django.db import transaction
from django.db.models import Q, Count, Max
from apps.bookings.models import Appointment
from apps.accounts.models import User
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from apps.bookings.permissions import IsManager, IsManagerOnly
from apps.core.models import PaymentGateway
from apps.core.models import SMSTemplate
from apps.core.sms_services import ALLOWED_TEMPLATE_VARIABLES
from apps.core.models import SMSCampaign, SMSCampaignRecipient
from apps.core.sms_services import create_sms_campaign
from apps.core.sms_campaign_search import get_campaign_customer_filters, campaign_customer_queryset
from apps.core.payment_crypto import encrypt_credentials


class PaymentGatewayInputSerializer(serializers.Serializer):
    provider_code = serializers.SlugField(max_length=60)
    name = serializers.CharField(max_length=120)
    environment = serializers.ChoiceField(choices=PaymentGateway.Environment.choices)
    credentials = serializers.DictField(required=False, write_only=True)
    enabled = serializers.BooleanField(required=False)
    is_default = serializers.BooleanField(required=False)
    priority = serializers.IntegerField(min_value=0, max_value=32767, required=False)


class ManagerBookingPaymentSettingsView(APIView):
    permission_classes = [IsAuthenticated, IsManager]

    def get(self, request):
        obj = SiteSettings.objects.first()
        if not obj:
            obj = SiteSettings.objects.create()
        return Response({
            "deposit_enabled": obj.deposit_mode != SiteSettings.DepositMode.DISABLED,
            "deposit_percent": int(Decimal(obj.deposit_fraction) * 100),
        })

    def patch(self, request):
        class InputSerializer(serializers.Serializer):
            deposit_enabled = serializers.BooleanField(required=False)
            deposit_percent = serializers.IntegerField(min_value=1, max_value=100, required=False)

        serializer = InputSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        obj = SiteSettings.objects.first()
        if not obj:
            obj = SiteSettings.objects.create()

        if "deposit_enabled" in data:
            obj.deposit_mode = (
                SiteSettings.DepositMode.OPTIONAL
                if data["deposit_enabled"]
                else SiteSettings.DepositMode.DISABLED
            )
        if "deposit_percent" in data:
            obj.deposit_fraction = Decimal(data["deposit_percent"]) / Decimal("100")

        obj.save()
        return Response({
            "deposit_enabled": obj.deposit_mode != SiteSettings.DepositMode.DISABLED,
            "deposit_percent": int(Decimal(obj.deposit_fraction) * 100),
        })

class ManagerPaymentGatewayListView(APIView):
    permission_classes = [IsAuthenticated, IsManagerOnly]

    def get(self, request):
        gateways = PaymentGateway.objects.all()
        return Response([
            {
                "id": item.pk,
                "provider_code": item.provider_code,
                "name": item.name,
                "environment": item.environment,
                "credentials_configured": bool(item.credentials_encrypted),
                "enabled": item.enabled,
                "is_default": item.is_default,
                "priority": item.priority,
                "adapter_available": False,
                "created_at": item.created_at,
                "updated_at": item.updated_at,
            }
            for item in gateways
        ])

    def post(self, request):
        serializer = PaymentGatewayInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        credentials = data.pop("credentials", None)
        if data.get("enabled", False):
            return Response(
                {"detail": "فعال‌سازی تا زمان نصب و تأیید آداپتور واقعی درگاه مجاز نیست."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if data.get("is_default", False):
            data["enabled"] = False
        if credentials is not None:
            data["credentials_encrypted"] = encrypt_credentials(credentials)
        try:
            with transaction.atomic():
                if data.get("is_default", False):
                    PaymentGateway.objects.filter(
                        environment=data["environment"], is_default=True
                    ).update(is_default=False)
                gateway = PaymentGateway.objects.create(**data)
        except Exception:
            raise
        return Response(
            {"id": gateway.pk, "detail": "تنظیمات درگاه ذخیره شد؛ درگاه هنوز عملیاتی نیست."},
            status=status.HTTP_201_CREATED,
        )


class ManagerPaymentGatewayDetailView(APIView):
    permission_classes = [IsAuthenticated, IsManagerOnly]

    def patch(self, request, pk):
        serializer = PaymentGatewayInputSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        credentials = data.pop("credentials", None)

        if data.get("enabled") is True:
            return Response(
                {"detail": "فعال‌سازی تا زمان نصب و تأیید آداپتور واقعی درگاه مجاز نیست."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if credentials is not None:
            data["credentials_encrypted"] = encrypt_credentials(credentials)

        with transaction.atomic():
            gateway = PaymentGateway.objects.select_for_update().filter(pk=pk).first()
            if not gateway:
                return Response(
                    {"detail": "درگاه پیدا نشد."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            for field, value in data.items():
                setattr(gateway, field, value)
            gateway.save()

            if gateway.is_default:
                PaymentGateway.objects.filter(
                    environment=gateway.environment,
                    is_default=True,
                ).exclude(pk=gateway.pk).update(is_default=False)

        return Response({"id": gateway.pk, "detail": "تنظیمات درگاه به‌روزرسانی شد."})
    def delete(self, request, pk):
        gateway = PaymentGateway.objects.filter(pk=pk).first()
        if not gateway:
            return Response({"detail": "درگاه پیدا نشد."}, status=status.HTTP_404_NOT_FOUND)
        gateway.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

class AmootSMSSettingsInputSerializer(serializers.Serializer):
    api_token = serializers.CharField(required=False, write_only=True, trim_whitespace=True)
    enabled = serializers.BooleanField(required=False)


class ManagerAmootSMSSettingsView(APIView):
    permission_classes = [IsAuthenticated, IsManagerOnly]

    def get(self, request):
        obj, _ = AmootSMSSettings.objects.get_or_create(pk=1)
        return Response({
            "enabled": obj.enabled,
            "token_configured": bool(obj.api_token_encrypted),
            "updated_at": obj.updated_at,
        })

    def patch(self, request):
        serializer = AmootSMSSettingsInputSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        obj, _ = AmootSMSSettings.objects.get_or_create(pk=1)

        if "api_token" in data:
            token = data["api_token"].strip()
            if not token:
                return Response(
                    {"detail": "API token cannot be blank."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            obj.api_token_encrypted = encrypt_credentials({"api_token": token})

        if "enabled" in data:
            if data["enabled"] and not obj.api_token_encrypted:
                return Response(
                    {"detail": "Save an API token before enabling SMS."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            obj.enabled = data["enabled"]

        obj.save()
        return Response({
            "enabled": obj.enabled,
            "token_configured": bool(obj.api_token_encrypted),
            "detail": "Amoot SMS settings saved.",
        })


class ManagerAmootSMSTestView(APIView):
    permission_classes = [IsAuthenticated, IsManagerOnly]

    def post(self, request):
        obj = AmootSMSSettings.objects.filter(pk=1).first()
        if not obj or not obj.api_token_encrypted:
            return Response(
                {"detail": "Configure the Amoot API token first."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            credentials = decrypt_credentials(obj.api_token_encrypted)
            token = credentials.get("api_token", "")
            if not token:
                return Response(
                    {"detail": "Stored Amoot API token is invalid."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            account_status(token)
        except ImproperlyConfigured:
            return Response(
                {"connected": False, "detail": "Amoot credentials configuration is invalid."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except AmootSMSAPIError:
            return Response(
                {"connected": False, "detail": "Amoot connection test failed."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response({
            "connected": True,
            "detail": "Amoot connection test successful.",
        })


class AmootSMSSendTestSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if isinstance(data, dict):
            data = data.copy()
            mobile = data.get("mobile")
            if isinstance(mobile, str):
                translation = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
                data["mobile"] = mobile.translate(translation)
        return super().to_internal_value(data)
    mobile = serializers.RegexField(
        regex=r"^09\d{9}$",
        max_length=11,
        min_length=11,
    )


class ManagerAmootSMSSendTestView(APIView):
    permission_classes = [IsAuthenticated, IsManagerOnly]

    def post(self, request):
        serializer = AmootSMSSendTestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        mobile = serializer.validated_data["mobile"]

        obj = AmootSMSSettings.objects.filter(pk=1).first()
        if not obj or not obj.enabled or not obj.api_token_encrypted:
            return Response(
                {"detail": "SMS must be enabled and configured before sending a test."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            credentials = decrypt_credentials(obj.api_token_encrypted)
            token = credentials.get("api_token", "")
            if not token:
                return Response(
                    {"detail": "Stored SMS credentials are invalid."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )

            result = send_simple(
                token,
                mobile,
                "این یک پیامک آزمایشی از سامانه Hugo Barbershop است.",
            )
        except ImproperlyConfigured:
            return Response(
                {"detail": "SMS credentials configuration is invalid."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except AmootSMSAPIError as exc:
            return Response(
                {
                    "detail": "The SMS provider could not accept the test message.",
                    "diagnostic_code": exc.diagnostic_code,
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        returned_mobile = normalize_iranian_mobile(result.get("Mobile", ""))
        if not returned_mobile or returned_mobile != normalize_iranian_mobile(mobile):
            return Response(
                {"detail": "The provider response recipient did not match the requested number."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        message_id = result.get("MessageID")
        if message_id is None or str(message_id).strip() == "":
            return Response(
                {"detail": "The provider did not return a message ID."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        if isinstance(message_id, bool):
            return Response({"detail": "The provider returned an invalid message ID."}, status=status.HTTP_502_BAD_GATEWAY)
        try:
            message_id_value = int(message_id)
            if message_id_value <= 0 or message_id_value > 9223372036854775807 or str(message_id_value) != str(message_id).strip():
                raise ValueError
        except (TypeError, ValueError):
            return Response({"detail": "The provider returned an invalid message ID."}, status=status.HTTP_502_BAD_GATEWAY)

        log, created = SMSDeliveryLog.objects.get_or_create(
            message_id=message_id_value,
            defaults={
                "mobile": mobile,
                "provider_status": str(result.get("Status", ""))[:60],
                "message_type": SMSDeliveryLog.MessageType.TEST,
                "created_by": request.user,
            },
        )
        if not created:
            return Response({"detail": "The provider returned a message ID that is already recorded.", "diagnostic_code": "DUPLICATE_MESSAGE_ID"}, status=status.HTTP_502_BAD_GATEWAY)

        return Response({
            "accepted": True,
            "message_id": str(message_id),
            "provider_status": str(result.get("Status", "")),
            "detail": "The SMS request was accepted by the provider; delivery is not yet confirmed.",
        })


class ManagerAmootSMSDeliveryView(APIView):
    permission_classes = [IsAuthenticated, IsManager]

    def get(self, request, message_id):
        log = SMSDeliveryLog.objects.filter(message_id=message_id).first()
        if not log:
            return Response(
                {"detail": "SMS delivery record not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        obj = AmootSMSSettings.objects.filter(pk=1).first()
        if not obj or not obj.api_token_encrypted:
            return Response(
                {"detail": "SMS credentials are not configured."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        try:
            credentials = decrypt_credentials(obj.api_token_encrypted)
            token = credentials.get("api_token", "")
            if not token:
                return Response(
                    {"detail": "Stored SMS credentials are invalid."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            result = get_delivery(token, message_id)
        except ImproperlyConfigured:
            return Response(
                {"detail": "SMS credentials configuration is invalid."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except AmootSMSAPIError as exc:
            return Response(
                {
                    "detail": "The SMS provider delivery query failed.",
                    "diagnostic_code": exc.diagnostic_code,
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        if not isinstance(result, dict):
            return Response(
                {"detail": "The provider returned an invalid delivery response."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        data = result.get("Data")
        if not isinstance(data, dict):
            return Response(
                {"detail": "The provider returned an invalid delivery response."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        returned_id = data.get("MessageID")
        if isinstance(returned_id, bool) or str(returned_id) != str(message_id):
            return Response(
                {"detail": "The provider response message ID did not match."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        delivery_type = data.get("DeliveryType")
        if (
            isinstance(delivery_type, bool)
            or not isinstance(delivery_type, (int, str))
            or not str(delivery_type).strip()
        ):
            return Response(
                {"detail": "The provider returned an invalid delivery type."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        log.delivery_status = str(delivery_type)[:60]
        log.last_checked_at = timezone.now()
        log.save(
            update_fields=[
                "delivery_status",
                "last_checked_at",
                "updated_at",
            ]
        )

        return Response({
            "message_id": str(message_id),
            "provider_status": log.provider_status,
            "delivery_type": delivery_type,
            "provider_operation_status": result.get("Status", ""),
            "provider_status_text": result.get("StatusText", ""),
            "last_checked_at": log.last_checked_at,
        })


class ManagerAmootSMSDeliveryListView(APIView):
    permission_classes = [IsAuthenticated, IsManager]

    def get(self, request):
        try:
            page = int(request.query_params.get("page", 1))
            page_size = int(request.query_params.get("page_size", 20))
        except (TypeError, ValueError):
            return Response(
                {"detail": "Page and page_size must be integers."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if page < 1 or page_size < 1 or page_size > 100:
            return Response(
                {"detail": "Page must be positive and page_size must be between 1 and 100."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        queryset = SMSDeliveryLog.objects.order_by("-created_at")
        total = queryset.count()
        start = (page - 1) * page_size
        logs = queryset[start:start + page_size]

        return Response({
            "count": total,
            "page": page,
            "page_size": page_size,
            "results": [
                {
                    "message_id": str(log.message_id),
                    "mobile": log.mobile,
                    "provider_status": log.provider_status,
                    "delivery_status": log.delivery_status,
                    "message_type": log.message_type,
                    "created_at": log.created_at,
                    "last_checked_at": log.last_checked_at,
                }
                for log in logs
            ],
        })

class SMSTemplateUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = SMSTemplate
        fields = ("event", "name", "body", "enabled", "updated_at")
        read_only_fields = ("event", "updated_at")

    def validate_body(self, value):
        if not value or not value.strip() or len(value) > 500:
            raise serializers.ValidationError(
                "Template body must contain 1 to 500 characters."
            )

        event = self.context.get("event")
        allowed_variables = ALLOWED_TEMPLATE_VARIABLES.get(event)
        if allowed_variables is None:
            raise serializers.ValidationError("Unsupported template event.")

        try:
            for _, field_name, format_spec, conversion in string.Formatter().parse(value):
                if field_name is None:
                    continue
                if (
                    not re.fullmatch(r"[a-z][a-z0-9_]*", field_name)
                    or field_name not in allowed_variables
                    or format_spec
                    or conversion is not None
                ):
                    raise serializers.ValidationError(
                        "Template contains an unsupported variable."
                    )
        except ValueError as exc:
            raise serializers.ValidationError(
                "Template formatting is invalid."
            ) from exc

        return value

    def update(self, instance, validated_data):
        instance = super().update(instance, validated_data)
        instance.updated_by = self.context["request"].user
        instance.save(update_fields=["updated_by"])
        return instance


class ManagerSMSTemplateView(APIView):
    permission_classes = [IsAuthenticated, IsManager]

    def get(self, request):
        templates = SMSTemplate.objects.all()
        return Response([
            {
                "event": item.event,
                "name": item.name,
                "body": item.body,
                "enabled": item.enabled,
                "allowed_variables": sorted(
                    ALLOWED_TEMPLATE_VARIABLES.get(item.event, set())
                ),
                "updated_at": item.updated_at,
            }
            for item in templates
        ])

    def patch(self, request, event):
        template = SMSTemplate.objects.filter(event=event).first()
        if template is None:
            return Response(
                {"detail": "SMS template not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = SMSTemplateUpdateSerializer(
            template,
            data=request.data,
            partial=True,
            context={"event": event, "request": request},
        )
        serializer.is_valid(raise_exception=True)
        template = serializer.save()

        return Response({
            "event": template.event,
            "name": template.name,
            "body": template.body,
            "enabled": template.enabled,
            "updated_at": template.updated_at,
        })

class SMSCampaignCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=160, trim_whitespace=True)
    body = serializers.CharField(max_length=500, trim_whitespace=True)
    audience = serializers.ChoiceField(choices=("single", "all", "selected", "filtered"))
    customer_id = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    customer_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        allow_empty=False,
    )
    filters = serializers.DictField(required=False)
    idempotency_key = serializers.UUIDField(required=True)

    def validate(self, attrs):
        audience = attrs["audience"]
        customer_id = attrs.get("customer_id")
        customer_ids = attrs.get("customer_ids")
        filters = attrs.get("filters")

        if audience == "single":
            if customer_id is None or customer_ids is not None or filters is not None:
                raise serializers.ValidationError(
                    "A single-recipient campaign requires only customer_id."
                )
        elif audience == "all":
            if customer_id is not None or customer_ids is not None or filters is not None:
                raise serializers.ValidationError(
                    "An all-customer campaign cannot include customer filters."
                )
        elif audience == "selected":
            if customer_id is not None or filters is not None or not customer_ids:
                raise serializers.ValidationError(
                    "A selected campaign requires customer_ids only."
                )
        elif audience == "filtered":
            if customer_id is not None or customer_ids is not None or filters is None:
                raise serializers.ValidationError(
                    "A filtered campaign requires a filters object only."
                )
        return attrs


def _sms_campaign_page(request):
    try:
        page = int(request.query_params.get("page", 1))
        page_size = int(request.query_params.get("page_size", 20))
    except (TypeError, ValueError):
        return None, None, None

    if page < 1 or page_size < 1 or page_size > 100:
        return None, None, None

    return page, page_size, (page - 1) * page_size

class ManagerSMSCampaignCustomersView(APIView):
    permission_classes = [IsAuthenticated, IsManager]

    def get(self, request):
        filters = get_campaign_customer_filters(request.query_params)
        queryset = campaign_customer_queryset(filters)
        eligible_count = User.objects.filter(role=User.Role.CUSTOMER, is_active=True, phone_verified=True, phone__regex=r'^09[0-9]{9}$').count()

        page, page_size, start = _sms_campaign_page(request)
        if page is None:
            return Response(
                {"detail": "Page must be positive and page_size must be between 1 and 100."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        total = queryset.count()
        customers = queryset[start:start + page_size]

        barbers = User.objects.filter(
            role=User.Role.BARBER,
            is_active=True,
        ).order_by("first_name", "last_name", "pk")

        return Response({
            "count": total,
            "eligible_count": eligible_count,
            "page": page,
            "page_size": page_size,
            "filters": {
                "ranking": filters["ranking"],
                "period": filters["period"],
                "start_date": filters["start_date"].isoformat(),
                "end_date": filters["end_date"].isoformat(),
                "barber_id": filters["barber_id"],
                "search": filters["search"],
            },
            "barbers": [
                {
                    "id": barber.pk,
                    "name": f"{barber.first_name} {barber.last_name}".strip(),
                    "phone": barber.phone,
                }
                for barber in barbers
            ],
            "results": [
                {
                    "id": customer.pk,
                    "name": f"{customer.first_name} {customer.last_name}".strip(),
                    "phone": customer.phone,
                    "appointments_count": customer.appointments_count,
                    "last_appointment_at": customer.last_appointment_at,
                }
                for customer in customers
            ],
        })

class ManagerSMSCampaignListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsManager]

    def get(self, request):
        page, page_size, start = _sms_campaign_page(request)
        if page is None:
            return Response(
                {"detail": "Page must be positive and page_size must be between 1 and 100."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        queryset = SMSCampaign.objects.order_by("-created_at")
        total = queryset.count()
        campaigns = queryset[start:start + page_size]

        return Response({
            "count": total,
            "page": page,
            "page_size": page_size,
            "results": [
                {
                    "id": item.pk,
                    "name": item.name,
                    "audience": item.audience_filter.get("type", ""),
                    "status": item.status,
                    "total_recipients": item.total_recipients,
                    "sent_count": item.sent_count,
                    "failed_count": item.failed_count,
                    "created_at": item.created_at,
                    "started_at": item.started_at,
                    "completed_at": item.completed_at,
                }
                for item in campaigns
            ],
        })

    def post(self, request):
        serializer = SMSCampaignCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            campaign = create_sms_campaign(
                name=data["name"],
                body=data["body"],
                created_by=request.user,
                audience=data["audience"],
                customer_id=data.get("customer_id"),
                customer_ids=data.get("customer_ids"),
                filters=data.get("filters"),
                idempotency_key=data["idempotency_key"],
            )
        except ValidationError as exc:
            return Response(
                {"detail": getattr(exc, "messages", [str(exc)])},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response({
            "id": campaign.pk,
            "name": campaign.name,
            "body": campaign.body,
            "audience": campaign.audience_filter.get("type", ""),
            "status": campaign.status,
            "total_recipients": campaign.total_recipients,
            "sent_count": campaign.sent_count,
            "failed_count": campaign.failed_count,
            "idempotency_key": str(campaign.idempotency_key),
            "created_at": campaign.created_at,
        }, status=status.HTTP_201_CREATED)


class ManagerSMSCampaignDetailView(APIView):
    permission_classes = [IsAuthenticated, IsManager]

    def get(self, request, campaign_id):
        campaign = SMSCampaign.objects.filter(pk=campaign_id).first()
        if campaign is None:
            return Response(
                {"detail": "SMS campaign not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        page, page_size, start = _sms_campaign_page(request)
        if page is None:
            return Response(
                {"detail": "Page must be positive and page_size must be between 1 and 100."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        recipients = campaign.recipients.select_related("customer").order_by("id")
        total = recipients.count()
        recipients = recipients[start:start + page_size]

        return Response({
            "campaign": {
                "id": campaign.pk,
                "name": campaign.name,
                "body": campaign.body,
                "audience": campaign.audience_filter.get("type", ""),
                "status": campaign.status,
                "total_recipients": campaign.total_recipients,
                "sent_count": campaign.sent_count,
                "failed_count": campaign.failed_count,
                "created_at": campaign.created_at,
                "started_at": campaign.started_at,
                "completed_at": campaign.completed_at,
            },
            "recipients": {
                "count": total,
                "page": page,
                "page_size": page_size,
                "results": [
                    {
                        "id": item.pk,
                        "customer_id": item.customer_id,
                        "customer_name": (
                            f"{item.customer.first_name or ''} {item.customer.last_name or ''}".strip()
                            if item.customer else ""
                        ),
                        "mobile": item.mobile,
                        "status": item.status,
                        "attempts": item.attempts,
                        "provider_message_id": item.provider_message_id,
                        "provider_status": item.provider_status,
                        "last_error": item.last_error,
                        "sent_at": item.sent_at,
                    }
                    for item in recipients
                ],
            },
        })