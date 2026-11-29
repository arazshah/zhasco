from django import forms
from django.contrib import admin
from unfold.admin import ModelAdmin
from core.jalali import IssuedOnJalaliFilter, JalaliDateField
from core.templatetags.zh import jdate

from regulations.models import DIGITS, Regulation


class RegulationForm(forms.ModelForm):
    issued_on = JalaliDateField(label="تاریخ ابلاغ (شمسی)")

    class Meta:
        model = Regulation
        fields = "__all__"


@admin.register(Regulation)
class RegulationAdmin(ModelAdmin):
    form = RegulationForm
    list_display = ["title", "kind", "number", "jalali_date", "is_published"]
    list_filter = ["kind", "is_published", IssuedOnJalaliFilter]
    list_editable = ["is_published"]
    search_fields = ["title", "number", "summary"]
    fields = ["title", "kind", "number", "issued_on", "summary", "cover", "file", "is_published"]

    @admin.display(description="تاریخ ابلاغ", ordering="issued_on")
    def jalali_date(self, obj):
        return jdate(obj.issued_on, "short")

    def get_search_results(self, request, queryset, search_term):
        results, distinct = super().get_search_results(request, queryset, search_term)
        normalized = search_term.translate(DIGITS)
        if normalized != search_term:
            results |= queryset.filter(number__icontains=normalized)
        return results, distinct
