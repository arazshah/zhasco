from django import forms
from django.contrib import admin
from django.db import models
from unfold.admin import ModelAdmin, TabularInline
from unfold.contrib.filters.admin import ChoicesDropdownFilter, RelatedDropdownFilter
from core.widgets import RichTextWidget, ServiceListWidget
from unfold.decorators import action, display

from projects.models import Project, ProjectImage, ServiceArea
from core.jalali import JalaliDateTextField


class ProjectForm(forms.ModelForm):
    contract_date = JalaliDateTextField(label="تاریخ قرارداد (شمسی)", required=False, max_length=10)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "employer" in self.fields:
            self.fields["employer"].required = True
            if self.instance.client and not self.instance.employer_id:
                self.fields["employer"].help_text = f"نام ثبت‌شده قبلی: {self.instance.client}"

    class Meta:
        model = Project
        fields = "__all__"


class ProjectImageInline(TabularInline):
    model = ProjectImage
    extra = 1
    fields = ["image", "caption", "order"]


class ServiceAreaForm(forms.ModelForm):
    class Meta:
        model = ServiceArea
        fields = "__all__"
        widgets = {"bullets": ServiceListWidget}


@admin.register(ServiceArea)
class ServiceAreaAdmin(ModelAdmin):
    formfield_overrides = {models.TextField: {"widget": RichTextWidget}}
    form = ServiceAreaForm

    list_display = ["title", "slug", "project_count", "is_published", "order"]
    list_editable = ["is_published", "order"]
    prepopulated_fields = {}
    fields = ["title", "slug", "icon", "summary", "image", "bullets", "body", "order", "is_published"]

    @display(description="تعداد پروژه")
    def project_count(self, obj):
        return obj.projects.count()


@admin.register(Project)
class ProjectAdmin(ModelAdmin):
    formfield_overrides = {models.TextField: {"widget": RichTextWidget}}
    form = ProjectForm
    list_display = ["short_title", "province", "service", "client_short", "status_badge", "end_label", "is_featured", "is_published"]
    list_editable = ["is_featured", "is_published"]
    list_filter = [("employer", RelatedDropdownFilter), ("province", RelatedDropdownFilter), ("service", RelatedDropdownFilter),
                   ("status", ChoicesDropdownFilter), "is_published", "is_featured"]
    list_filter_submit = True
    search_fields = ["title", "employer__name", "client", "county", "contract_number"]
    autocomplete_fields = ["employer"]
    list_select_related = ["employer", "province", "service"]
    list_per_page = 30
    inlines = [ProjectImageInline]
    actions = ["publish", "unpublish"]
    fieldsets = [
        ("مشخصات اصلی", {"fields": ["title", "province", "county", "service", "employer"]}),
        ("وضعیت و زمان‌بندی", {"fields": ["status", ("end_year", "end_month"), "scale"]}),
        ("قرارداد", {"fields": ["contract_row", ("contract_number", "contract_date"), "show_contract_number"]}),
        ("توضیحات و تصویر", {"fields": ["description", "cover"]}),
        ("انتشار", {"fields": ["is_published", "is_featured"]}),
    ]

    @display(description="عنوان پروژه")
    def short_title(self, obj):
        return obj.title[:70] + ("…" if len(obj.title) > 70 else "")

    @display(description="کارفرما")
    def client_short(self, obj):
        return obj.employer_name[:40]

    @display(description="وضعیت", label={"تکمیل‌شده": "success", "در حال اجرا": "warning"})
    def status_badge(self, obj):
        return obj.get_status_display()

    @display(description="اتمام")
    def end_label(self, obj):
        return obj.end_label

    @action(description="انتشار پروژه‌های انتخاب‌شده")
    def publish(self, request, queryset):
        queryset.update(is_published=True)

    @action(description="عدم انتشار پروژه‌های انتخاب‌شده")
    def unpublish(self, request, queryset):
        queryset.update(is_published=False)
