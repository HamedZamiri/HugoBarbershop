
from datetime import timedelta, datetime, time
from io import BytesIO

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html

from PIL import Image, UnidentifiedImageError

from .models import Appointment, BookingHold, BookingPaymentAttempt
from .services import (
    ACTIVE_STATUSES,
    approve_appointment,
    cancel_manager_appointment,
    reject_appointment,
    review_booking_payment,
)


def gregorian_to_jalali(gy, gm, gd):
    """Convert a Gregorian date to a Jalali (Solar Hijri) date."""
    month_days = [
        0, 31, 59, 90, 120, 151,
        181, 212, 243, 273, 304, 334,
    ]

    if gy > 1600:
        jy = 979
        gy -= 1600
    else:
        jy = 0
        gy -= 621

    gy2 = gy + 1 if gm > 2 else gy

    days = (
        365 * gy
        + (gy2 + 3) // 4
        - (gy2 + 99) // 100
        + (gy2 + 399) // 400
        - 80
        + gd
        + month_days[gm - 1]
    )

    jy += 33 * (days // 12053)
    days %= 12053

    jy += 4 * (days // 1461)
    days %= 1461

    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365

    if days < 186:
        jm = 1 + days // 31
        jd = 1 + days % 31
    else:
        jm = 7 + (days - 186) // 30
        jd = 1 + (days - 186) % 30

    return jy, jm, jd


def to_persian_digits(value):
    return str(value).translate(
        str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
    )


def format_jalali_datetime(value):
    if not value:
        return "—"

    if timezone.is_aware(value):
        value = timezone.localtime(value)

    jy, jm, jd = gregorian_to_jalali(
        value.year,
        value.month,
        value.day,
    )

    date_text = f"{jy:04d}/{jm:02d}/{jd:02d}"
    time_text = value.strftime("%H:%M")

    return to_persian_digits(
        f"{date_text} - {time_text}"
    )


# ---------------------------------------------------------
# Jalali date filter
# ---------------------------------------------------------

class JalaliDateFilter(admin.SimpleListFilter):
    title = "تاریخ شمسی"
    parameter_name = "starts_at__jy"

    def __init__(self, request, params, model, model_admin):
        super().__init__(
            request,
            params,
            model,
            model_admin,
        )

        for parameter in (
            "starts_at__jm",
            "starts_at__jd",
        ):
            if parameter in params:
                self.used_parameters[parameter] = params.pop(
                    parameter
                )[-1]

    def expected_parameters(self):
        return [
            "starts_at__jy",
            "starts_at__jm",
            "starts_at__jd",
        ]

    def lookups(self, request, model_admin):
        return [
            ("jalali", "انتخاب تاریخ از نوار بالای صفحه"),
        ]

    def has_output(self):
        return True

    def queryset(self, request, queryset):
        return queryset


# ---------------------------------------------------------
# Appointment form
# ---------------------------------------------------------

class AppointmentAdminForm(forms.ModelForm):

    class Meta:
        model = Appointment
        fields = "__all__"

    def clean(self):
        cleaned_data = super().clean()

        new_status = cleaned_data.get("status")
        manager_note = cleaned_data.get(
            "manager_note",
            "",
        ).strip()

        old_status = (
            self.instance.status
            if self.instance.pk
            else None
        )

        if new_status == Appointment.Status.REJECTED:

            if not manager_note:
                self.add_error(
                    "manager_note",
                    "برای رد نوبت، وارد کردن دلیل الزامی است.",
                )

            if old_status and old_status not in [
                Appointment.Status.PENDING,
                Appointment.Status.REJECTED,
            ]:
                self.add_error(
                    "status",
                    "فقط نوبت‌های در انتظار تأیید قابل رد هستند.",
                )

        if (
            new_status == Appointment.Status.CONFIRMED
            and self.instance.pk
        ):
            if self.instance.payment_status not in (
                Appointment.PaymentStatus.PAID,
                Appointment.PaymentStatus.NOT_REQUIRED,
            ):
                self.add_error(
                    "status",
                    "تا زمان تأیید پرداخت، امکان تأیید نوبت وجود ندارد.",
                )

        if (
            new_status == Appointment.Status.CONFIRMED
            and old_status
            and old_status not in [
                Appointment.Status.PENDING,
                Appointment.Status.CONFIRMED,
            ]
        ):
            self.add_error(
                "status",
                "فقط نوبت‌های در انتظار تأیید قابل تأیید هستند.",
            )

        if (
            new_status == Appointment.Status.CANCELLED
            and old_status
            and old_status != Appointment.Status.CANCELLED
        ):
            self.add_error(
                "status",
                "برای لغو نوبت از عملیات لغو مدیر استفاده کنید.",
            )

        if old_status and new_status != old_status:

            allowed_transitions = {
                Appointment.Status.PENDING: {
                    Appointment.Status.CONFIRMED,
                    Appointment.Status.REJECTED,
                },
                Appointment.Status.CONFIRMED: {
                    Appointment.Status.COMPLETED,
                    Appointment.Status.NO_SHOW,
                },
            }

            if new_status not in allowed_transitions.get(
                old_status,
                set(),
            ):
                self.add_error(
                    "status",
                    "تغییر وضعیت از این مسیر مجاز نیست.",
                )

        return cleaned_data


# ---------------------------------------------------------
# Appointment actions
# ---------------------------------------------------------

@admin.action(description="تأیید نوبت‌های انتخاب‌شده")
def approve_selected_appointments(modeladmin, request, queryset):

    count = 0
    skipped = 0

    for appointment in queryset.filter(
        status=Appointment.Status.PENDING
    ):
        try:
            approve_appointment(
                appointment_id=appointment.pk,
                manager=request.user,
            )
            count += 1

        except ValueError:
            skipped += 1

    modeladmin.message_user(
        request,
        (
            f"{count} نوبت تأیید شد؛ "
            f"{skipped} نوبت به دلیل پرداخت‌نشدن "
            "یا وضعیت نامعتبر تأیید نشد."
        ),
        messages.SUCCESS if skipped == 0 else messages.WARNING,
    )


@admin.action(description="لغو نوبت‌های انتخاب‌شده")
def cancel_selected_appointments(modeladmin, request, queryset):

    count = 0
    skipped = 0

    for appointment in queryset.filter(
        status__in=ACTIVE_STATUSES
    ):
        try:
            cancel_manager_appointment(
                appointment_id=appointment.pk,
                manager=request.user,
                reason="لغو توسط مدیر از پنل مدیریت",
            )
            count += 1

        except ValueError:
            skipped += 1

    modeladmin.message_user(
        request,
        (
            f"{count} نوبت لغو و مبالغ پرداخت‌شده بازپرداخت شد؛ "
            f"{skipped} مورد رد شد."
        ),
        messages.SUCCESS if skipped == 0 else messages.WARNING,
    )


# ---------------------------------------------------------
# Appointment admin
# ---------------------------------------------------------

@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):

    form = AppointmentAdminForm

    list_display = (
        "id",
        "details_link",
        "customer_full_name",
        "service_name_snapshot",
        "starts_at_jalali",
        "ends_at_jalali",
        "status",
        "price_snapshot",
        "deposit_status",
        "payment_method",
        "payment_status",
        "payment_amount",
        "amount_paid",
        "amount_refunded",
        "payment_deadline",
        "receipt_attempts",
    )

    list_display_links = ("details_link",)

    list_filter = (
        "status",
        "payment_status",
        "payment_method",
        "service",
        JalaliDateFilter,
    )

    search_fields = (
        "customer__phone",
        "customer__first_name",
        "customer__last_name",
        "service_name_snapshot",
    )

    date_hierarchy = "starts_at"

    change_list_template = (
        "admin/bookings/appointment/change_list.html"
    )

    ordering = ("-starts_at",)

    readonly_fields = (
        "customer_display",
        "service",
        "starts_at",
        "ends_at",
        "service_name_snapshot",
        "price_snapshot",
        "duration_snapshot",
        "deposit_amount",
        "deposit_status",
        "payment_method",
        "payment_status",
        "payment_amount",
        "amount_paid",
        "amount_refunded",
        "payment_deadline",
        "receipt_attempts",
        "created_at",
        "updated_at",
        "cancelled_at",
        "cancelled_by",
    )

    actions = (
        approve_selected_appointments,
        cancel_selected_appointments,
    )

    fieldsets = (
        (
            "اطلاعات نوبت",
            {
                "fields": (
                    "customer_display",
                    "service",
                    "starts_at",
                    "ends_at",
                    "status",
                ),
            },
        ),
        (
            "اطلاعات خدمت و مبلغ",
            {
                "fields": (
                    "service_name_snapshot",
                    "price_snapshot",
                    "duration_snapshot",
                    "deposit_amount",
                    "deposit_status",
                    "payment_method",
                    "payment_status",
                    "payment_amount",
                    "amount_paid",
                    "amount_refunded",
                    "payment_deadline",
                    "receipt_attempts",
                ),
            },
        ),
        (
            "یادداشت‌ها",
            {
                "fields": (
                    "customer_note",
                    "manager_note",
                    "cancellation_reason",
                ),
            },
        ),
        (
            "اطلاعات لغو",
            {
                "fields": (
                    "cancelled_at",
                    "cancelled_by",
                ),
            },
        ),
        (
            "تاریخ ثبت",
            {
                "fields": (
                    "created_at",
                    "updated_at",
                ),
            },
        ),
    )

    @admin.display(description="جزئیات")
    def details_link(self, obj):
        url = reverse(
            "admin:bookings_appointment_change",
            args=[obj.pk],
        )

        return format_html(
            '<a href="{}">مشاهده جزئیات</a>',
            url,
        )

    @admin.display(
        description="شروع",
        ordering="starts_at",
    )
    def starts_at_jalali(self, obj):
        return format_jalali_datetime(obj.starts_at)

    @admin.display(
        description="پایان",
        ordering="ends_at",
    )
    def ends_at_jalali(self, obj):
        return format_jalali_datetime(obj.ends_at)

    @admin.display(description="مشتری")
    def customer_display(self, obj):

        customer = obj.customer
        full_name = customer.get_full_name().strip()

        label = (
            f"{full_name} — {customer.phone}"
            if full_name
            else customer.phone
        )

        url = reverse(
            "admin:accounts_user_change",
            args=[customer.pk],
        )

        return format_html(
            '<a href="{}">{}</a>',
            url,
            label,
        )

    @admin.display(
        description="نام و نام خانوادگی مشتری",
        ordering="customer__first_name",
    )
    def customer_full_name(self, obj):

        full_name = obj.customer.get_full_name().strip()

        return full_name or obj.customer.phone

    def lookup_allowed(self, lookup, value, request=None):

        jalali_lookups = {
            "starts_at__jy",
            "starts_at__jm",
            "starts_at__jd",
        }

        if lookup in jalali_lookups:
            return True

        return super().lookup_allowed(
            lookup,
            value,
            request,
        )

    def get_queryset(self, request):

        from .templatetags.appointment_jalali import (
            _jalali_range,
        )

        queryset = super().get_queryset(request).select_related(
            "customer",
            "service",
            "cancelled_by",
        )

        jalali_year = request.GET.get("starts_at__jy")
        jalali_month = request.GET.get("starts_at__jm")
        jalali_day = request.GET.get("starts_at__jd")

        if jalali_year:

            try:
                start_date, end_date = _jalali_range(
                    int(jalali_year),
                    int(jalali_month) if jalali_month else None,
                    int(jalali_day) if jalali_day else None,
                )

                start_datetime = timezone.make_aware(
                    datetime.combine(
                        start_date,
                        time.min,
                    )
                )

                end_datetime = timezone.make_aware(
                    datetime.combine(
                        end_date,
                        time.min,
                    )
                )

                queryset = queryset.filter(
                    starts_at__gte=start_datetime,
                    starts_at__lt=end_datetime,
                )

            except (TypeError, ValueError):
                pass

        return queryset

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):

        old_status = (
            form.initial.get("status")
            if change
            else None
        )

        new_status = form.cleaned_data.get("status")

        if (
            change
            and old_status != new_status
            and new_status == Appointment.Status.REJECTED
        ):

            try:
                reject_appointment(
                    appointment_id=obj.pk,
                    manager=request.user,
                    reason=form.cleaned_data.get(
                        "manager_note",
                        "",
                    ),
                )

            except ValueError as exc:
                self.message_user(
                    request,
                    str(exc),
                    messages.ERROR,
                )

            else:
                self.message_user(
                    request,
                    "نوبت رد شد و در صورت وجود، مبلغ پرداخت‌شده بازپرداخت شد.",
                    messages.SUCCESS,
                )

            return

        if (
            change
            and old_status != new_status
            and new_status == Appointment.Status.CONFIRMED
        ):

            try:
                approve_appointment(
                    appointment_id=obj.pk,
                    manager=request.user,
                )

            except ValueError as exc:
                self.message_user(
                    request,
                    str(exc),
                    messages.ERROR,
                )

            else:
                self.message_user(
                    request,
                    "نوبت با موفقیت تأیید شد.",
                    messages.SUCCESS,
                )

            return

        super().save_model(
            request,
            obj,
            form,
            change,
        )


# ---------------------------------------------------------
# Booking payment attempt form
# ---------------------------------------------------------

class BookingPaymentAttemptAdminForm(forms.ModelForm):

    review_action = forms.ChoiceField(
        label="اقدام بررسی",
        required=False,
        choices=[
            ("", "---------"),
            ("approve", "تأیید پرداخت"),
            ("reject", "رد رسید"),
        ],
    )

    review_reason = forms.CharField(
        label="دلیل رد رسید",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    class Meta:
        model = BookingPaymentAttempt
        fields = "__all__"

    def clean(self):

        cleaned = super().clean()

        if (
            cleaned.get("review_action") == "reject"
            and not cleaned.get("review_reason", "").strip()
        ):
            self.add_error(
                "review_reason",
                "برای رد رسید، وارد کردن دلیل الزامی است.",
            )

        return cleaned


# ---------------------------------------------------------
# Booking payment attempt admin
# ---------------------------------------------------------

@admin.register(BookingPaymentAttempt)
class BookingPaymentAttemptAdmin(admin.ModelAdmin):

    form = BookingPaymentAttemptAdminForm

    list_display = (
        "id",
        "customer_full_name",
        "appointment",
        "attempt_number",
        "status",
        "reviewed_by",
        "reviewed_at",
        "created_at",
    )

    list_filter = (
        "status",
        "attempt_number",
        "created_at",
    )

    search_fields = (
        "appointment__customer__phone",
        "appointment__customer__first_name",
        "appointment__customer__last_name",
        "appointment__service_name_snapshot",
    )

    @admin.display(
        description="نام و نام خانوادگی مشتری",
        ordering="appointment__customer__first_name",
    )
    def customer_full_name(self, obj):

        customer = obj.appointment.customer
        full_name = customer.get_full_name().strip()

        return full_name or customer.phone

    def get_queryset(self, request):

        return super().get_queryset(request).select_related(
            "appointment",
            "appointment__customer",
            "reviewed_by",
        )

    receipt_model_fields = tuple(
        field.name
        for field in BookingPaymentAttempt._meta.fields
        if field.name != "receipt"
    )

    readonly_fields = receipt_model_fields + (
        "receipt_preview",
    )

    receipt_fieldset_fields = tuple(
        "receipt_preview" if field.name == "receipt"
        else field.name
        for field in BookingPaymentAttempt._meta.fields
    )

    fieldsets = (
        (
            "اطلاعات رسید",
            {
                "fields": receipt_fieldset_fields,
            },
        ),
        (
            "بررسی مدیر",
            {
                "fields": (
                    "review_action",
                    "review_reason",
                ),
            },
        ),
    )

    def get_urls(self):

        custom_urls = [
            path(
                "<int:object_id>/receipt-preview/",
                self.admin_site.admin_view(
                    self.receipt_preview_view
                ),
                name="bookings_bookingpaymentattempt_receipt_preview",
            ),
        ]

        return custom_urls + super().get_urls()

    @admin.display(description="پیش‌نمایش تصویر رسید")
    def receipt_preview(self, obj):

        if not obj or not obj.pk or not obj.receipt:
            return "تصویری برای این پرداخت ثبت نشده است."

        url = reverse(
            "admin:bookings_bookingpaymentattempt_receipt_preview",
            args=[obj.pk],
        )

        return format_html(
            '<a href="{}" target="_blank" rel="noopener">'
            '<img src="{}" alt="تصویر رسید پرداخت" '
            'style="max-width:480px; max-height:480px; '
            'object-fit:contain; border:1px solid #ddd; '
            'border-radius:6px;">'
            '</a>',
            url,
            url,
        )

    def receipt_preview_view(self, request, object_id):

        if not (
            request.user.is_superuser
            or getattr(
                request.user,
                "role",
                "",
            ) in ("manager", "barber")
        ):
            raise PermissionDenied

        attempt = get_object_or_404(
            BookingPaymentAttempt.objects.select_related(
                "appointment",
                "appointment__customer",
            ),
            pk=object_id,
        )

        if not attempt.receipt:
            raise Http404("تصویر رسید موجود نیست.")

        if attempt.status in (
            BookingPaymentAttempt.Status.APPROVED,
            BookingPaymentAttempt.Status.REJECTED,
        ):

            if (
                not attempt.reviewed_at
                or attempt.reviewed_at
                <= timezone.now() - timedelta(days=7)
            ):
                raise Http404(
                    "مهلت مشاهده تصویر رسید به پایان رسیده است."
                )

        try:

            with attempt.receipt.open("rb") as receipt_file:
                image_data = receipt_file.read()

            with Image.open(BytesIO(image_data)) as image:
                image_format = image.format
                image.verify()

        except (
            OSError,
            ValueError,
            UnidentifiedImageError,
            Image.DecompressionBombError,
        ):
            raise Http404("فایل رسید معتبر نیست.")

        content_types = {
            "JPEG": "image/jpeg",
            "PNG": "image/png",
            "WEBP": "image/webp",
        }

        content_type = content_types.get(image_format)

        if not content_type:
            raise Http404(
                "فرمت تصویر رسید پشتیبانی نمی‌شود."
            )

        response = HttpResponse(
            image_data,
            content_type=content_type,
        )

        response["Content-Disposition"] = (
            'inline; filename="booking-receipt"'
        )

        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"

        return response

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):

        action = form.cleaned_data.get("review_action")

        if not action:
            return

        try:

            review_booking_payment(
                attempt_id=obj.pk,
                reviewer=request.user,
                action=action,
                rejection_reason=form.cleaned_data.get(
                    "review_reason",
                    "",
                ),
            )

        except ValueError as exc:

            self.message_user(
                request,
                str(exc),
                messages.ERROR,
            )

            return

        self.message_user(
            request,
            "رسید پرداخت بررسی شد.",
            messages.SUCCESS,
        )


# ---------------------------------------------------------
# Booking hold form
# ---------------------------------------------------------

class BookingHoldAdminForm(forms.ModelForm):

    class Meta:
        model = BookingHold
        fields = "__all__"

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        self.fields["customer"].label_from_instance = (
            lambda user: (
                f"{user.get_full_name().strip()} — {user.phone}"
                if user.get_full_name().strip()
                else user.phone
            )
        )


# ---------------------------------------------------------
# Booking hold admin
# ---------------------------------------------------------

@admin.register(BookingHold)
class BookingHoldAdmin(admin.ModelAdmin):

    form = BookingHoldAdminForm

    list_display = (
        "id",
        "customer_full_name",
        "starts_at",
        "ends_at",
        "expires_at",
    )

    search_fields = (
        "customer__first_name",
        "customer__last_name",
        "customer__phone",
    )

    list_filter = ("expires_at",)

    ordering = ("-created_at",)

    @admin.display(
        description="نام و نام خانوادگی مشتری",
        ordering="customer__first_name",
    )
    def customer_full_name(self, obj):

        full_name = obj.customer.get_full_name().strip()

        return full_name or obj.customer.phone

    def get_queryset(self, request):

        return super().get_queryset(request).select_related(
            "customer"
        )
