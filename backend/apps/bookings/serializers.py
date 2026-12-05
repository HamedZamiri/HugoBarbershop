from rest_framework import serializers
from .models import Appointment, BookingPaymentAttempt


class AppointmentCreateSerializer(serializers.Serializer):
    service_id = serializers.IntegerField()
    barber_id = serializers.IntegerField(min_value=1)
    starts_at = serializers.DateTimeField()
    customer_note = serializers.CharField(required=False, allow_blank=True)
    payment_method = serializers.ChoiceField(choices=["wallet", "card_transfer", "gateway"])
    payment_option = serializers.ChoiceField(choices=["full", "deposit"], default="full", required=False)


class ManualAppointmentCreateSerializer(serializers.Serializer):
    customer_id = serializers.IntegerField(min_value=1)
    service_id = serializers.IntegerField(min_value=1)
    starts_at = serializers.DateTimeField()
    payment_method = serializers.ChoiceField(choices=["in_person", "wallet"])
    customer_note = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class AppointmentCancelSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=1000)


class CustomerBookingPaymentAttemptSerializer(serializers.ModelSerializer):
    receipt_available = serializers.SerializerMethodField()

    class Meta:
        model = BookingPaymentAttempt
        fields = ["id", "attempt_number", "status", "rejection_reason", "receipt_available", "reviewed_at", "expires_at", "created_at"]
        read_only_fields = fields

    def get_receipt_available(self, obj):
        return bool(obj.receipt)


class AppointmentSerializer(serializers.ModelSerializer):
    payment_attempts = CustomerBookingPaymentAttemptSerializer(many=True, read_only=True)
    service = serializers.StringRelatedField()
    barber_id = serializers.IntegerField(read_only=True, allow_null=True)
    barber_name = serializers.SerializerMethodField()
    cancelled_by_phone = serializers.CharField(source="cancelled_by.phone", read_only=True, allow_null=True)
    payment_method_display = serializers.CharField(source="get_payment_method_display", read_only=True)
    payment_status_display = serializers.CharField(source="get_payment_status_display", read_only=True)
    remaining_amount = serializers.IntegerField(read_only=True)

    class Meta:
        model = Appointment
        fields = [
            "id", "service", "barber_id", "barber_name", "starts_at", "ends_at", "status", "customer_note",
            "service_name_snapshot", "price_snapshot", "duration_snapshot",
            "deposit_amount", "deposit_status", "payment_method", "payment_method_display",
            "payment_status", "payment_status_display", "payment_amount", "amount_paid", "amount_refunded",
            "remaining_amount", "payment_deadline", "receipt_attempts", "payment_attempts", "created_at",
            "cancellation_reason", "cancelled_at", "cancelled_by_phone",
        ]
        read_only_fields = fields


    def get_barber_name(self, obj):
        return obj.barber.get_full_name().strip() if obj.barber else ""


class BookingReceiptSubmitSerializer(serializers.Serializer):
    receipt = serializers.ImageField()


class BookingPaymentAttemptSerializer(serializers.ModelSerializer):
    receipt_available = serializers.SerializerMethodField()
    appointment_id = serializers.IntegerField(source="appointment.id", read_only=True)
    service_name = serializers.CharField(source="appointment.service_name_snapshot", read_only=True)
    customer_phone = serializers.CharField(source="appointment.customer.phone", read_only=True)
    payment_amount = serializers.IntegerField(source="appointment.payment_amount", read_only=True)
    starts_at = serializers.DateTimeField(source="appointment.starts_at", read_only=True)

    class Meta:
        model = BookingPaymentAttempt
        fields = [
            "id", "appointment_id", "service_name", "customer_phone", "payment_amount", "starts_at",
            "attempt_number", "status", "rejection_reason", "receipt_available", "reviewed_at", "expires_at", "created_at",
        ]
        read_only_fields = fields

    def get_receipt_available(self, obj):
        return bool(obj.receipt)


class BookingPaymentReviewSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["approve", "reject"])
    rejection_reason = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True)

    def validate(self, attrs):
        if attrs["action"] == "reject" and not attrs.get("rejection_reason", "").strip():
            raise serializers.ValidationError({
                "rejection_reason": "برای رد رسید، وارد کردن دلیل الزامی است."
            })
        return attrs


class ManagerAppointmentSerializer(serializers.ModelSerializer):
    customer_name = serializers.SerializerMethodField()
    customer_phone = serializers.CharField(source="customer.phone", read_only=True)
    barber_id = serializers.IntegerField(read_only=True, allow_null=True)
    barber_name = serializers.SerializerMethodField()
    barber_phone = serializers.CharField(source="barber.phone", read_only=True, allow_null=True)
    service_name = serializers.CharField(source="service_name_snapshot", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    payment_method_display = serializers.CharField(source="get_payment_method_display", read_only=True)
    payment_status_display = serializers.CharField(source="get_payment_status_display", read_only=True)
    payment_attempts = BookingPaymentAttemptSerializer(many=True, read_only=True)
    remaining_amount = serializers.IntegerField(read_only=True)

    class Meta:
        model = Appointment
        fields = [
            "id", "customer_name", "customer_phone", "barber_id", "barber_name", "barber_phone", "service_name",
            "starts_at", "ends_at", "status", "status_display",
            "customer_note", "manager_note", "cancellation_reason",
            "price_snapshot", "duration_snapshot", "deposit_amount",
            "deposit_status", "payment_method", "payment_method_display",
            "payment_status", "payment_status_display", "payment_amount",
            "amount_paid", "amount_refunded", "remaining_amount",
            "payment_deadline", "receipt_attempts", "payment_attempts",
            "created_at", "updated_at",
        ]
        read_only_fields = fields

    def get_barber_name(self, obj):
        return obj.barber.get_full_name().strip() if obj.barber else ""

    def get_customer_name(self, obj):
        return obj.customer.get_full_name().strip() or obj.customer.phone


class ManagerCancellationReasonSerializer(serializers.ModelSerializer):
    cancellation_reason = serializers.CharField(max_length=1000, allow_blank=False)

    class Meta:
        model = Appointment
        fields = ["cancellation_reason"]

class ManagerAppointmentActionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["approve", "reject", "cancel"])
    reason = serializers.CharField(required=False, allow_blank=True, max_length=1000)

    def validate(self, attrs):
        if attrs["action"] in ("reject", "cancel") and not attrs.get("reason", "").strip():
            raise serializers.ValidationError({"reason": "برای رد یا لغو نوبت، وارد کردن دلیل الزامی است."})
        return attrs
