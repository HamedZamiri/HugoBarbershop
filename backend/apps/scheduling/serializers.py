from rest_framework import serializers
from .models import BusinessHours, BlockedPeriod


class BusinessHoursSerializer(serializers.ModelSerializer):
    class Meta:
        model = BusinessHours
        fields = [
            "id",
            "weekday",
            "is_open",
            "opens_at",
            "closes_at",
            "break_starts_at",
            "break_ends_at",
        ]
        read_only_fields = ["id", "weekday"]

    def validate(self, attrs):
        instance = self.instance

        is_open = attrs.get(
            "is_open",
            instance.is_open if instance else True,
        )
        opens_at = attrs.get(
            "opens_at",
            instance.opens_at if instance else None,
        )
        closes_at = attrs.get(
            "closes_at",
            instance.closes_at if instance else None,
        )
        break_starts_at = attrs.get(
            "break_starts_at",
            instance.break_starts_at if instance else None,
        )
        break_ends_at = attrs.get(
            "break_ends_at",
            instance.break_ends_at if instance else None,
        )

        if not is_open:
            return attrs

        if not opens_at or not closes_at:
            raise serializers.ValidationError(
                "برای روز کاری، ساعت شروع و پایان الزامی است."
            )

        if closes_at <= opens_at:
            raise serializers.ValidationError(
                {"closes_at": "ساعت پایان باید بعد از ساعت شروع باشد."}
            )

        if bool(break_starts_at) != bool(break_ends_at):
            raise serializers.ValidationError(
                "برای زمان استراحت، هر دو ساعت شروع و پایان را وارد کنید."
            )

        if break_starts_at and not (
            opens_at < break_starts_at < break_ends_at < closes_at
        ):
            raise serializers.ValidationError(
                "بازه استراحت باید کاملاً داخل ساعت کاری باشد."
            )

        return attrs


class BlockedPeriodSerializer(serializers.ModelSerializer):
    created_by = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = BlockedPeriod
        fields = [
            "id",
            "starts_at",
            "ends_at",
            "reason",
            "created_by",
            "created_at",
        ]
        read_only_fields = ["id", "created_by", "created_at"]

    def validate(self, attrs):
        starts_at = attrs.get(
            "starts_at",
            self.instance.starts_at if self.instance else None,
        )
        ends_at = attrs.get(
            "ends_at",
            self.instance.ends_at if self.instance else None,
        )

        if starts_at and ends_at and ends_at <= starts_at:
            raise serializers.ValidationError({
                "ends_at": "پایان بازه مسدودشده باید بعد از شروع آن باشد."
            })

        return attrs

    def create(self, validated_data):
        validated_data["created_by"] = self.context["request"].user
        return super().create(validated_data)
