from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class BusinessHours(models.Model):
    # weekday: Monday=0 ... Sunday=6
    weekday = models.PositiveSmallIntegerField(unique=True)
    is_open = models.BooleanField(default=True)
    opens_at = models.TimeField(null=True, blank=True)
    closes_at = models.TimeField(null=True, blank=True)
    break_starts_at = models.TimeField(null=True, blank=True)
    break_ends_at = models.TimeField(null=True, blank=True)

    def clean(self):
        super().clean()
        if self.weekday > 6:
            raise ValidationError({"weekday": "روز هفته باید عددی بین صفر تا شش باشد."})
        if not self.is_open:
            return
        if not self.opens_at or not self.closes_at:
            raise ValidationError("برای روز کاری، ساعت شروع و پایان الزامی است.")
        if self.closes_at <= self.opens_at:
            raise ValidationError({"closes_at": "ساعت پایان باید بعد از ساعت شروع باشد."})
        has_break_start = bool(self.break_starts_at)
        has_break_end = bool(self.break_ends_at)
        if has_break_start != has_break_end:
            raise ValidationError("برای زمان استراحت، هر دو ساعت شروع و پایان را وارد کنید.")
        if has_break_start:
            if not (self.opens_at < self.break_starts_at < self.break_ends_at < self.closes_at):
                raise ValidationError("بازه استراحت باید کاملاً داخل ساعت کاری باشد و پایان آن بعد از شروع باشد.")


class BlockedPeriod(models.Model):
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    reason = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["starts_at"]

    def clean(self):
        super().clean()
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError({"ends_at": "پایان بازه مسدودشده باید بعد از شروع آن باشد."})
