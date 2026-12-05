from rest_framework import serializers

from .models import WalletTopUpRequest, WalletTransaction


class WalletTopUpRequestCreateSerializer(serializers.ModelSerializer):
    amount = serializers.IntegerField(min_value=1)

    class Meta:
        model = WalletTopUpRequest
        fields = ["id", "amount", "receipt", "status", "created_at"]
        read_only_fields = ["id", "status", "created_at"]

    def validate_receipt(self, value):
        if not value:
            raise serializers.ValidationError("تصویر رسید پرداخت الزامی است.")
        return value

    def create(self, validated_data):
        return WalletTopUpRequest.objects.create(
            user=self.context["request"].user,
            payment_method=WalletTopUpRequest.PaymentMethod.CARD_TRANSFER,
            **validated_data,
        )


class WalletTransactionSerializer(serializers.ModelSerializer):
    transaction_type_display = serializers.CharField(
        source="get_transaction_type_display", read_only=True
    )

    class Meta:
        model = WalletTransaction
        fields = [
            "id", "transaction_type", "transaction_type_display", "amount",
            "balance_after", "description", "reference", "appointment", "created_at",
        ]
        read_only_fields = fields


class WalletTopUpRequestListSerializer(serializers.ModelSerializer):
    receipt_available = serializers.SerializerMethodField()

    class Meta:
        model = WalletTopUpRequest
        fields = [
            "id", "amount", "payment_method", "status", "rejection_reason",
            "receipt_available", "reviewed_at", "created_at",
        ]
        read_only_fields = fields

    def get_receipt_available(self, obj):
        return bool(obj.receipt)


class ManagerTopUpRequestSerializer(WalletTopUpRequestListSerializer):
    user_phone = serializers.CharField(source="user.phone", read_only=True)
    reviewed_by_phone = serializers.CharField(
        source="reviewed_by.phone", read_only=True, allow_null=True
    )

    class Meta(WalletTopUpRequestListSerializer.Meta):
        fields = WalletTopUpRequestListSerializer.Meta.fields + [
            "user_phone", "reviewed_by_phone",
        ]


class TopUpReviewSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["approve", "reject"])
    rejection_reason = serializers.CharField(
        required=False, allow_blank=True, trim_whitespace=True
    )

    def validate(self, attrs):
        if attrs["action"] == "reject" and not attrs.get("rejection_reason", "").strip():
            raise serializers.ValidationError({
                "rejection_reason": "برای رد درخواست، وارد کردن دلیل الزامی است."
            })
        return attrs
