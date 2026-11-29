"""Jalali input at the presentation boundary; Django keeps Gregorian dates."""
import datetime
import re

import jdatetime
from django import forms
from django.contrib import admin
from django.forms.utils import from_current_timezone, to_current_timezone
from django.utils import timezone
from unfold.widgets import UnfoldAdminTextInputWidget

DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def parse_date(value):
    match = re.fullmatch(r"(\d{4})[/\-](\d{1,2})[/\-](\d{1,2})", value.translate(DIGITS).strip())
    if not match:
        raise ValueError("Invalid Jalali date")
    year, month, day = map(int, match.groups())
    # Do not silently interpret contemporary Gregorian years as Jalali.
    if not 1000 <= year <= 1700:
        raise ValueError("Invalid Jalali year")
    return jdatetime.date(year, month, day).togregorian()


class JalaliDateField(forms.DateField):
    widget = UnfoldAdminTextInputWidget(attrs={"placeholder": "۱۴۰۵/۰۹/۰۸", "dir": "ltr"})

    def prepare_value(self, value):
        if isinstance(value, datetime.date):
            return jdatetime.date.fromgregorian(date=value).strftime("%Y/%m/%d")
        return value

    def to_python(self, value):
        if value in self.empty_values:
            return None
        if isinstance(value, datetime.datetime):
            return value.date()
        if isinstance(value, datetime.date):
            return value
        try:
            return parse_date(value)
        except (ValueError, OverflowError, TypeError, AttributeError):
            raise forms.ValidationError("تاریخ شمسی معتبر را وارد کنید (مثال: ۱۴۰۵/۰۹/۰۸).", code="invalid")


class JalaliDateTimeField(forms.DateTimeField):
    widget = UnfoldAdminTextInputWidget(attrs={"placeholder": "۱۴۰۵/۰۹/۰۸ ۱۴:۳۰", "dir": "ltr"})

    def prepare_value(self, value):
        if isinstance(value, datetime.datetime):
            local = to_current_timezone(value)
            date = jdatetime.date.fromgregorian(date=local.date()).strftime("%Y/%m/%d")
            return f"{date} {local.time().isoformat()}"
        return value

    def to_python(self, value):
        if value in self.empty_values:
            return None
        if isinstance(value, datetime.datetime):
            return from_current_timezone(value)
        try:
            date, time = value.translate(DIGITS).strip().split()
            if not re.fullmatch(r"\d{1,2}:\d{2}(:\d{2}(\.\d{1,6})?)?", time):
                raise ValueError("Invalid time")
            hour, rest = time.split(":", 1)
            return from_current_timezone(datetime.datetime.combine(
                parse_date(date), datetime.time.fromisoformat(f"{hour.zfill(2)}:{rest}")
            ))
        except (ValueError, OverflowError, TypeError, AttributeError):
            raise forms.ValidationError("تاریخ و ساعت شمسی معتبر را وارد کنید (مثال: ۱۴۰۵/۰۹/۰۸ ۱۴:۳۰).", code="invalid")


class JalaliDateTextField(forms.CharField):
    """For legacy fields that already store a Jalali date as text."""
    widget = JalaliDateField.widget

    def to_python(self, value):
        value = super().to_python(value)
        if not value:
            return value
        try:
            return jdatetime.date.fromgregorian(date=parse_date(value)).strftime("%Y/%m/%d")
        except (ValueError, OverflowError):
            raise forms.ValidationError("تاریخ شمسی معتبر را وارد کنید.", code="invalid")


class JalaliAdminMixin:
    def formfield_for_dbfield(self, db_field, request, **kwargs):
        from django.db import models

        if isinstance(db_field, (models.DateTimeField, models.DateField)):
            field_class = JalaliDateTimeField if isinstance(db_field, models.DateTimeField) else JalaliDateField
            return db_field.formfield(form_class=field_class, widget=field_class.widget,
                                      label=f"{db_field.verbose_name} (شمسی)", **kwargs)
        return super().formfield_for_dbfield(db_field, request, **kwargs)


class IssuedOnJalaliFilter(admin.SimpleListFilter):
    title = "تاریخ ابلاغ (شمسی)"
    parameter_name = "jalali_period"

    def lookups(self, request, model_admin):
        return [("today", "امروز"), ("week", "۷ روز گذشته"),
                ("month", "ماه جاری شمسی"), ("year", "سال جاری شمسی")]

    def queryset(self, request, queryset):
        today = timezone.localdate()
        jd = jdatetime.date.fromgregorian(date=today)
        if self.value() == "today":
            return queryset.filter(issued_on=today)
        if self.value() == "week":
            return queryset.filter(issued_on__range=(today - datetime.timedelta(days=6), today))
        if self.value() == "month":
            start = jdatetime.date(jd.year, jd.month, 1)
            end = jdatetime.date(jd.year + (jd.month == 12), jd.month % 12 + 1, 1)
        elif self.value() == "year":
            start, end = jdatetime.date(jd.year, 1, 1), jdatetime.date(jd.year + 1, 1, 1)
        else:
            return queryset
        return queryset.filter(issued_on__gte=start.togregorian(), issued_on__lt=end.togregorian())
