import calendar
import re
from datetime import date, datetime, time, timedelta

from django.db.models import Count, Max, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.bookings.models import Appointment


def _subtract_months(value, months):
    month_index = value.year * 12 + value.month - 1 - months
    year, month_zero = divmod(month_index, 12)
    month = month_zero + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


def _parse_iso_date(value, field_name):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValidationError({
            field_name: "Date must use YYYY-MM-DD format."
        })


def get_campaign_customer_filters(params):
    ranking = params.get("ranking", "most")
    period = params.get("period", "3")

    if ranking not in ("most", "least"):
        raise ValidationError({"ranking": "Choose most or least."})

    if period not in ("3", "6", "12", "custom"):
        raise ValidationError({"period": "Choose 3, 6, 12 or custom."})

    today = timezone.localdate()

    if period == "custom":
        start_date = _parse_iso_date(params.get("start_date"), "start_date")
        end_date = _parse_iso_date(params.get("end_date"), "end_date")

        if start_date > end_date:
            raise ValidationError({
                "end_date": "End date must be on or after start date."
            })

        if (end_date - start_date).days > 3660:
            raise ValidationError({
                "end_date": "Date range cannot exceed 10 years."
            })
    else:
        months = int(period)
        start_date = _subtract_months(today, months)
        end_date = today

    start_at = timezone.make_aware(
        datetime.combine(start_date, time.min)
    )
    end_at = timezone.make_aware(
        datetime.combine(end_date + timedelta(days=1), time.min)
    )

    barber_id = params.get("barber_id")
    if barber_id not in (None, ""):
        try:
            barber_id = int(barber_id)
        except (TypeError, ValueError):
            raise ValidationError({"barber_id": "Invalid barber ID."})

        if barber_id < 1 or not User.objects.filter(
            pk=barber_id,
            role=User.Role.BARBER,
            is_active=True,
        ).exists():
            raise ValidationError({"barber_id": "Barber not found."})
    else:
        barber_id = None

    search = str(params.get("search", "")).strip()[:100]

    return {
        "ranking": ranking,
        "period": period,
        "start_date": start_date,
        "end_date": end_date,
        "start_at": start_at,
        "end_at": end_at,
        "barber_id": barber_id,
        "search": search,
    }


def campaign_customer_queryset(filters):
    appointments = Appointment.objects.filter(
        status=Appointment.Status.COMPLETED,
        starts_at__gte=filters["start_at"],
        starts_at__lt=filters["end_at"],
    )

    if filters["barber_id"] is not None:
        appointments = appointments.filter(
            barber_id=filters["barber_id"]
        )

    stats = appointments.values("customer_id").annotate(
        appointments_count=Count("id"),
        last_appointment_at=Max("starts_at"),
    )

    eligible = User.objects.filter(
        role=User.Role.CUSTOMER,
        is_active=True,
        phone_verified=True,
        phone__regex=r"^09[0-9]{9}$",
    )

    if filters["search"]:
        search = filters["search"]
        name_query = Q(first_name__icontains=search) | Q(
            last_name__icontains=search
        ) | Q(phone__icontains=search)

        parts = search.split()
        if len(parts) > 1:
            name_query |= Q(first_name__icontains=parts[0]) & Q(
                last_name__icontains=parts[-1]
            )

        normalized_phone = re.sub(r"[\s\-()+]", "", search)
        if normalized_phone.startswith("0098"):
            normalized_phone = "0" + normalized_phone[4:]
        elif normalized_phone.startswith("98"):
            normalized_phone = "0" + normalized_phone[2:]
        elif len(normalized_phone) == 10 and normalized_phone.startswith("9"):
            normalized_phone = "0" + normalized_phone

        if re.fullmatch(r"09[0-9]{9}", normalized_phone):
            name_query |= Q(phone=normalized_phone)

        eligible = eligible.filter(name_query)

    queryset = eligible.filter(
        pk__in=stats.values("customer_id")
    ).annotate(
        appointments_count=Count(
            "appointments",
            filter=Q(
                appointments__status=Appointment.Status.COMPLETED,
                appointments__starts_at__gte=filters["start_at"],
                appointments__starts_at__lt=filters["end_at"],
                **(
                    {"appointments__barber_id": filters["barber_id"]}
                    if filters["barber_id"] is not None
                    else {}
                ),
            ),
        ),
        last_appointment_at=Max(
            "appointments__starts_at",
            filter=Q(
                appointments__status=Appointment.Status.COMPLETED,
                appointments__starts_at__gte=filters["start_at"],
                appointments__starts_at__lt=filters["end_at"],
                **(
                    {"appointments__barber_id": filters["barber_id"]}
                    if filters["barber_id"] is not None
                    else {}
                ),
            ),
        ),
    )

    if filters["ranking"] == "most":
        return queryset.order_by("-appointments_count", "-last_appointment_at", "pk")

    return queryset.order_by("appointments_count", "-last_appointment_at", "pk")