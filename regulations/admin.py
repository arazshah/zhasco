import datetime

import jdatetime
from django import forms
from django.contrib import admin
from unfold.admin import ModelAdmin
from unfold.widgets import UnfoldAdminTextInputWidget

from regulations.models import DIGITS, Regulation


class JalaliDateField(forms.DateField):
    widget = UnfoldAdminTextInputWidget(attrs={"placeholder": "۱۴۰۵/۰۹/۰۸", "dir": "ltr"})

    def prepare_value(self, value):
        if isinstance(value, datetime.date):
            return jdatetime.date.fromgregorian(date=value).strftime("%Y/%m/%d")
        return value

    def to_python(self, value):
        if value in self.empty_values:
            return None
        if isinstance(value, datetime.date):
            return value
        try:
            year, month, day = map(int, value.translate(DIGITS).strip().replace("-", "/").split("/"))
            return jdatetime.date(year, month, day).togregorian()
        except (ValueError, OverflowError):
            raise forms.ValidationError("تاریخ شمسی معتبر را وارد کنید (مثال: ۱۴۰۵/۰۹/۰۸).")


class RegulationForm(forms.ModelForm):
    issued_on = JalaliDateField(label="تاریخ ابلاغ (شمسی)")

    class Meta:
        model = Regulation
        fields = "__all__"


@admin.register(Regulation)
class RegulationAdmin(ModelAdmin):
    form = RegulationForm
    list_display = ["title", "kind", "number", "jalali_date", "is_published"]
    list_filter = ["kind", "is_published", "issued_on"]
    list_editable = ["is_published"]
    search_fields = ["title", "number", "summary"]
    fields = ["title", "kind", "number", "issued_on", "summary", "cover", "file", "is_published"]

    @admin.display(description="تاریخ ابلاغ", ordering="issued_on")
    def jalali_date(self, obj):
        return jdatetime.date.fromgregorian(date=obj.issued_on).strftime("%Y/%m/%d")

    def get_search_results(self, request, queryset, search_term):
        results, distinct = super().get_search_results(request, queryset, search_term)
        normalized = search_term.translate(DIGITS)
        if normalized != search_term:
            results |= queryset.filter(number__icontains=normalized)
        return results, distinct
