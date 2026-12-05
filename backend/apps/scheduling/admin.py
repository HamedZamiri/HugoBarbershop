
from django import forms
from django.contrib import admin
from django.db.models import Case, When, Value, IntegerField

from .models import BusinessHours, BlockedPeriod


# ترتیب روزهای هفته بر اساس تقویم ایران
WEEKDAYS = [
    (5, "شنبه"),
    (6, "یکشنبه"),
    (0, "دوشنبه"),
    (1, "سه‌شنبه"),
    (2, "چهارشنبه"),
    (3, "پنجشنبه"),
    (4, "جمعه"),
]


class BusinessHoursAdminForm(forms.ModelForm):
    weekday = forms.TypedChoiceField(
        label="روز هفته",
        choices=WEEKDAYS,
        coerce=int,
    )

    class Meta:
        model = BusinessHours
        fields = "__all__"


@admin.register(BusinessHours)
class BusinessHoursAdmin(admin.ModelAdmin):
    form = BusinessHoursAdminForm

    list_display = (
        "weekday_display",
        "is_open",
        "opens_at",
        "closes_at",
        "break_starts_at",
        "break_ends_at",
    )

    list_display_links = ("weekday_display",)

    def get_queryset(self, request):
        qs = super().get_queryset(request)

        return qs.annotate(
            iran_weekday_order=Case(
                When(weekday=5, then=Value(0)),
                When(weekday=6, then=Value(1)),
                When(weekday=0, then=Value(2)),
                When(weekday=1, then=Value(3)),
                When(weekday=2, then=Value(4)),
                When(weekday=3, then=Value(5)),
                When(weekday=4, then=Value(6)),
                output_field=IntegerField(),
            )
        ).order_by("iran_weekday_order")

    @admin.display(description="روز هفته")
    def weekday_display(self, obj):
        return dict(WEEKDAYS).get(obj.weekday, obj.weekday)


@admin.register(BlockedPeriod)
class BlockedPeriodAdmin(admin.ModelAdmin):
    list_display = (
        "starts_at",
        "ends_at",
        "reason",
        "created_by",
        "created_at",
    )

    list_filter = ("created_at",)

    search_fields = (
        "reason",
        "created_by__first_name",
        "created_by__last_name",
        "created_by__phone",
    )

    readonly_fields = ("created_at",)

    ordering = ("starts_at",)
