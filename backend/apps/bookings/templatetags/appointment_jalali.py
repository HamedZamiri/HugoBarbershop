from datetime import date, datetime, time, timedelta

from django import template
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext as _

register = template.Library()

PERSIAN_MONTHS = (
    "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
)
_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def _jalali_date(gdate):
    gy, gm, gd = gdate.year, gdate.month, gdate.day
    g_days_in_month = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    if gy > 1600:
        jy, gy = 979, gy - 1600
    else:
        jy, gy = 0, gy - 621
    gy2 = gy + 1 if gm > 2 else gy
    days = (365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100
            + (gy2 + 399) // 400 - 80 + gd + g_days_in_month[gm - 1])
    jy += 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm, jd = 1 + days // 31, 1 + days % 31
    else:
        jm, jd = 7 + (days - 186) // 30, 1 + (days - 186) % 30
    return jy, jm, jd


def _as_date(value):
    if isinstance(value, datetime):
        if timezone.is_aware(value):
            value = timezone.localtime(value)
        return value.date()
    return value


def _jalali_year_start(jy):
    # Jalali New Year falls around March 20/21; locate it exactly using the
    # same conversion routine used for labels.
    candidate = date(jy + 621, 3, 18)
    for offset in range(6):
        current = candidate + timedelta(days=offset)
        if _jalali_date(current) == (jy, 1, 1):
            return current
    raise ValueError("Unable to determine Jalali year boundary")


def _jalali_range(jy, jm=None, jd=None):
    year_start = _jalali_year_start(jy)
    if jm is None:
        start = year_start
        end = _jalali_year_start(jy + 1)
    else:
        month_offset = (jm - 1) * 31 if jm <= 6 else 186 + (jm - 7) * 30
        start = year_start + timedelta(days=month_offset)
        if jm < 7:
            month_length = 31
        elif jm < 12:
            month_length = 30
        else:
            month_length = (_jalali_year_start(jy + 1) - year_start).days - 336
        if jd is not None:
            start += timedelta(days=jd - 1)
            end = start + timedelta(days=1)
        else:
            end = start + timedelta(days=month_length)
    return start, end


def _aware_boundary(day):
    value = datetime.combine(day, time.min)
    if timezone.is_aware(timezone.now()):
        return timezone.make_aware(value, timezone.get_current_timezone())
    return value


def _label_number(value):
    return str(value).translate(_DIGITS)


def _label_month(year, month):
    return f"{PERSIAN_MONTHS[month - 1]} {_label_number(year)}"


def _query_link(cl, filters=None):
    ignored = ("starts_at__jy", "starts_at__jm", "starts_at__jd")
    return cl.get_query_string(filters or {}, ignored)


@register.simple_tag

def jalali_date_hierarchy(cl):
    """A Jalali date drill-down; query parameters are Jalali, filtering is by Gregorian ranges."""
    if not cl.date_hierarchy:
        return {"show": False}

    field_name = cl.date_hierarchy
    field = cl.opts.get_field(field_name)
    if not isinstance(field, (models.DateField, models.DateTimeField)):
        return {"show": False}

    jy = cl.params.get("starts_at__jy")
    jm = cl.params.get("starts_at__jm")
    jd = cl.params.get("starts_at__jd")

    dates = []
    for value in cl.root_queryset.values_list(field_name, flat=True).distinct():
        if value:
            dates.append(_as_date(value))
    jalali_dates = sorted(set(_jalali_date(value) for value in dates))

    def make_choice(label, year, month=None, day=None):
        params = {"starts_at__jy": str(year)}
        if month is not None:
            params["starts_at__jm"] = str(month)
        if day is not None:
            params["starts_at__jd"] = str(day)
        return {"title": label, "link": _query_link(cl, params)}

    if jy and jm and jd:
        year, month, day = int(jy), int(jm), int(jd)
        return {
            "show": True,
            "back": {
                "link": _query_link(cl, {"starts_at__jy": str(year), "starts_at__jm": str(month)}),
                "title": _label_month(year, month),
            },
            "choices": [{"title": _label_number(day)}],
        }
    if jy and jm:
        year, month = int(jy), int(jm)
        days = sorted({d for y, m, d in jalali_dates if y == year and m == month})
        return {
            "show": True,
            "back": {
                "link": _query_link(cl, {"starts_at__jy": str(year)}),
                "title": _label_number(year),
            },
            "choices": [make_choice(_label_number(day), year, month, day) for day in days],
        }
    if jy:
        year = int(jy)
        months = sorted({m for y, m, _ in jalali_dates if y == year})
        return {
            "show": True,
            "back": {"link": _query_link(cl), "title": _("همه تاریخ‌ها")},
            "choices": [make_choice(_label_month(year, month), year, month) for month in months],
        }

    years = sorted({y for y, _, _ in jalali_dates})
    return {
        "show": bool(years),
        "back": None,
        "choices": [make_choice(_label_number(year), year) for year in years],
    }
