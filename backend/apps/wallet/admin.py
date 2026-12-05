
from io import BytesIO

from django import forms
from django.contrib import admin, messages
from django.http import Http404, HttpResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html

from PIL import Image, UnidentifiedImageError

from .models import Wallet, WalletTransaction, WalletTopUpRequest
from .services import approve_topup_request, reject_topup_request
from apps.bookings.permissions import is_manager_user


class WalletTransactionInline(admin.TabularInline):
    model = WalletTransaction
    extra = 0
    can_delete = False
    show_change_link = False

    fields = (
        "transaction_type",
        "amount",
        "balance_after",
        "appointment",
        "description",
        "reference",
        "created_by",
        "created_at",
    )

    readonly_fields = fields

    ordering = ("-created_at",)

    def has_add_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Wallet)
class WalletAdmin(admin.ModelAdmin):
    exclude = ("user",)

    list_display = (
        "id",
        "customer_full_name",
        "balance",
        "updated_at",
        "details_link",
    )
    list_display_links = ("details_link",)

    search_fields = (
        "user__first_name",
        "user__last_name",
        "user__phone",
    )

    readonly_fields = (
        "customer_display",
        "balance",
        "created_at",
        "updated_at",
    )

    inlines = (WalletTransactionInline,)

    @admin.display(description="شماره همراه")
    def customer_display(self, obj):
        return obj.user.phone

    @admin.display(
        description="نام و نام خانوادگی مشتری",
        ordering="user__first_name",
    )
    def customer_full_name(self, obj):
        full_name = obj.user.get_full_name().strip()
        return full_name or obj.user.phone


    @admin.display(description="مشاهده جزئیات")
    def details_link(self, obj):
        url = reverse(
            f"admin:{obj._meta.app_label}_{obj._meta.model_name}_change",
            args=[obj.pk],
        )
        return format_html('<a href="{}">مشاهده جزئیات</a>', url)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("user")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(WalletTransaction)
class WalletTransactionAdmin(admin.ModelAdmin):
    exclude = ("wallet",)

    list_display = (
        "id",
        "customer_full_name",
        "transaction_type",
        "amount",
        "balance_after",
        "appointment",
        "created_at",
        "details_link",
    )
    list_display_links = ("details_link",)

    list_filter = (
        "transaction_type",
        "created_at",
    )

    search_fields = (
        "wallet__user__first_name",
        "wallet__user__last_name",
        "wallet__user__phone",
        "reference",
    )

    readonly_fields = [
        field.name
        for field in WalletTransaction._meta.fields
        if field.name != "wallet"
    ] + ["customer_display"]

    @admin.display(description="مشتری")
    def customer_display(self, obj):
        user = obj.wallet.user
        full_name = user.get_full_name().strip()
        return full_name or user.phone

    @admin.display(
        description="نام و نام خانوادگی مشتری",
        ordering="wallet__user__first_name",
    )
    def customer_full_name(self, obj):
        user = obj.wallet.user
        full_name = user.get_full_name().strip()
        return full_name or user.phone


    @admin.display(description="مشاهده جزئیات")
    def details_link(self, obj):
        url = reverse(
            f"admin:{obj._meta.app_label}_{obj._meta.model_name}_change",
            args=[obj.pk],
        )
        return format_html('<a href="{}">مشاهده جزئیات</a>', url)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            "wallet",
            "wallet__user",
            "appointment",
            "created_by",
        )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class WalletTopUpRequestAdminForm(forms.ModelForm):
    review_action = forms.ChoiceField(
        label="اقدام بررسی",
        required=False,
        choices=[
            ("", "---------"),
            ("approve", "تأیید شارژ"),
            ("reject", "رد درخواست"),
        ],
    )

    review_reason = forms.CharField(
        label="دلیل رد درخواست",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    class Meta:
        model = WalletTopUpRequest
        fields = "__all__"

    def clean(self):
        cleaned = super().clean()

        if (
            cleaned.get("review_action") == "reject"
            and not cleaned.get("review_reason", "").strip()
        ):
            self.add_error(
                "review_reason",
                "برای رد درخواست، وارد کردن دلیل الزامی است.",
            )

        return cleaned


@admin.register(WalletTopUpRequest)
class WalletTopUpRequestAdmin(admin.ModelAdmin):
    form = WalletTopUpRequestAdminForm

    list_display = (
        "id",
        "customer_full_name",
        "amount",
        "payment_method",
        "status",
        "created_at",
        "details_link",
    )
    list_display_links = ("details_link",)

    list_filter = (
        "status",
        "payment_method",
        "created_at",
    )

    search_fields = (
        "user__first_name",
        "user__last_name",
        "user__phone",
    )

    readonly_fields = [
        field.name
        for field in WalletTopUpRequest._meta.fields
        if field.name not in ("receipt", "user")
    ] + ["customer_display", "receipt_preview"]

    fieldsets = (
        (
            "اطلاعات درخواست",
            {
                "fields": (
                    "customer_display",
                    "amount",
                    "payment_method",
                    "receipt_preview",
                    "status",
                    "rejection_reason",
                    "reviewed_by",
                    "reviewed_at",
                    "created_at",
                )
            },
        ),
        (
            "بررسی مدیر",
            {
                "fields": ("review_action", "review_reason"),
            },
        ),
    )

    @admin.display(
        description="نام و نام خانوادگی مشتری",
        ordering="user__first_name",
    )
    def customer_full_name(self, obj):
        full_name = obj.user.get_full_name().strip()
        return full_name or obj.user.phone

    @admin.display(description="مشتری")
    def customer_display(self, obj):
        full_name = obj.user.get_full_name().strip()
        return full_name or obj.user.phone


    @admin.display(description="مشاهده جزئیات")
    def details_link(self, obj):
        url = reverse(
            f"admin:{obj._meta.app_label}_{obj._meta.model_name}_change",
            args=[obj.pk],
        )
        return format_html('<a href="{}">مشاهده جزئیات</a>', url)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            "user",
            "reviewed_by",
        )

    def get_urls(self):
        urls = super().get_urls()

        custom_urls = [
            path(
                "<int:object_id>/receipt-preview/",
                self.admin_site.admin_view(self.receipt_preview_view),
                name="wallet_wallettopuprequest_receipt_preview",
            ),
        ]

        return custom_urls + urls

    @admin.display(description="تصویر رسید")
    def receipt_preview(self, obj):
        if not obj or not obj.receipt:
            return "رسیدی ثبت نشده است."

        preview_url = reverse(
            "admin:wallet_wallettopuprequest_receipt_preview",
            args=[obj.pk],
        )

        return format_html(
            '<a href="{}" target="_blank" rel="noopener">'
            '<img src="{}" style="max-width:350px; '
            'max-height:350px; object-fit:contain; '
            'border:1px solid #ccc; padding:5px;" />'
            '</a>',
            preview_url,
            preview_url,
        )

    def receipt_preview_view(self, request, object_id):
        if not is_manager_user(request.user):
            raise Http404

        try:
            obj = WalletTopUpRequest.objects.get(pk=object_id)
        except WalletTopUpRequest.DoesNotExist:
            raise Http404

        if not obj.receipt:
            raise Http404

        if obj.status in (
            WalletTopUpRequest.Status.APPROVED,
            WalletTopUpRequest.Status.REJECTED,
        ):
            if (
                not obj.reviewed_at
                or timezone.now() - obj.reviewed_at
                > timezone.timedelta(days=7)
            ):
                raise Http404

        try:
            with obj.receipt.open("rb") as receipt_file:
                image_data = receipt_file.read()

            image = Image.open(BytesIO(image_data))

            allowed_formats = {
                "JPEG": "image/jpeg",
                "PNG": "image/png",
                "WEBP": "image/webp",
            }

            content_type = allowed_formats.get(image.format)

            if not content_type:
                raise Http404

            image.verify()

        except (
            UnidentifiedImageError,
            OSError,
            ValueError,
        ):
            raise Http404

        response = HttpResponse(
            image_data,
            content_type=content_type,
        )

        response["Content-Disposition"] = 'inline; filename="receipt"'
        response["Cache-Control"] = "private, no-store, max-age=0"
        response["X-Content-Type-Options"] = "nosniff"

        return response

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return is_manager_user(request.user)

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        action = form.cleaned_data.get("review_action")

        if not action:
            return

        try:
            if action == "approve":
                approve_topup_request(obj.pk, request.user)
                message = (
                    "درخواست شارژ تأیید شد و موجودی کیف پول افزایش یافت."
                )
            else:
                reject_topup_request(
                    obj.pk,
                    request.user,
                    form.cleaned_data.get("review_reason", ""),
                )
                message = "درخواست شارژ رد شد."

        except ValueError as exc:
            self.message_user(request, str(exc), messages.ERROR)
            return

        self.message_user(request, message, messages.SUCCESS)
