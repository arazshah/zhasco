from datetime import timedelta

from django import forms
from django.contrib import admin, messages
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from unfold.admin import ModelAdmin, TabularInline

from core.jalali import JalaliAdminMixin
from core.templatetags.zh import jdate
from .models import AccessLog, Attachment, Document, Membership, Revision, validate_file


class MembershipInline(TabularInline):
    model = Membership
    extra = 0


class DocumentInline(TabularInline):
    model = Document
    fields = ['category', 'title', 'related']
    extra = 0
    show_change_link = True

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Membership)
class MembershipAdmin(ModelAdmin):
    list_display = ['project', 'user', 'active']
    search_fields = ['project__title', 'user__username']
    list_filter = ['active']


@admin.register(Document)
class DocumentAdmin(ModelAdmin):
    list_display = ['title', 'project', 'category', 'versions']
    list_filter = ['category', 'project']
    search_fields = ['title', 'project__title']

    @admin.display(description='نسخه‌ها')
    def versions(self, obj):
        return format_html('<a href="{}?document__id__exact={}">مشاهده نسخه‌ها</a> · <a href="{}?document={}">ثبت نسخه</a>', reverse('admin:portal_revision_changelist'), obj.pk, reverse('admin:portal_revision_add'), obj.pk)

    def get_readonly_fields(self, request, obj=None):
        return ['project', 'category', 'title', 'related'] if obj and obj.revisions.exists() else []


class AttachmentForm(forms.ModelForm):
    upload = forms.FileField(label='فایل PDF یا تصویر', validators=[validate_file], required=False)

    class Meta:
        model = Attachment
        fields = ['title', 'upload']

    def clean(self):
        data = super().clean()
        if not self.instance.pk and not data.get('upload'):
            self.add_error('upload', 'بارگذاری فایل الزامی است.')
        return data

    def save(self, commit=True):
        instance = super().save(commit=False)
        if self.cleaned_data.get('upload'):
            instance.store(self.cleaned_data['upload'])
        if commit:
            instance.save()
        return instance


class AttachmentInline(TabularInline):
    model = Attachment
    form = AttachmentForm
    extra = 1
    readonly_fields = ['file_link']
    fields = ['title', 'upload', 'file_link']

    @admin.display(description='فایل موجود')
    def file_link(self, obj):
        if obj.pk:
            return format_html('<a href="{}">{}</a>', reverse('portal:staff_file', args=[obj.pk]), obj.filename)
        return ''

    def has_add_permission(self, request, obj=None):
        return not (obj and obj.published_at) and super().has_add_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return not (obj and obj.published_at) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return not (obj and obj.published_at) and super().has_delete_permission(request, obj)


class DueFilter(admin.SimpleListFilter):
    title = 'سررسید'
    parameter_name = 'due'

    def lookups(self, request, model_admin):
        return [('soon', '۳۰ روز آینده'), ('past', 'گذشته')]

    def queryset(self, request, queryset):
        today = timezone.localdate()
        if self.value() == 'soon':
            return queryset.filter(due_date__range=(today, today + timedelta(days=30)), published=True)
        if self.value() == 'past':
            return queryset.filter(due_date__lt=today, published=True)
        return queryset


@admin.register(Revision)
class RevisionAdmin(JalaliAdminMixin, ModelAdmin):
    inlines = [AttachmentInline]
    list_display = ['title', 'document', 'version', 'jalali_date', 'published']
    list_filter = ['document__category', 'document__project', 'published', DueFilter]
    search_fields = ['title', 'number', 'sender', 'recipient', 'reference']
    actions = ['publish', 'withdraw']
    readonly_fields = ['published', 'created_by', 'published_by', 'publication_time']
    fieldsets = [(None, {'fields': ['document', 'version', 'title', 'kind', 'number', 'date', 'notes']}),
                 ('مکاتبات', {'fields': ['direction', 'sender', 'recipient', 'reference']}),
                 ('قرارداد و صورت‌وضعیت', {'fields': ['period', 'state', 'bank', 'due_date', 'amounts']}),
                 ('سابقه', {'fields': ['published', 'created_by', 'published_by', 'publication_time']})]

    @admin.display(description='تاریخ سند')
    def jalali_date(self, obj):
        return jdate(obj.date)

    @admin.display(description='زمان انتشار')
    def publication_time(self, obj):
        return jdate(obj.published_at, 'datetime') if obj else ''

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.published_at:
            return [*self.readonly_fields, *[f.name for f in Revision._meta.fields if f.editable and f.name != 'id']]
        return self.readonly_fields

    def has_delete_permission(self, request, obj=None):
        return bool(obj and not obj.published_at and super().has_delete_permission(request, obj))

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def has_publish_permission(self, request):
        return request.user.has_perm('portal.publish_revision')

    @admin.action(description='انتشار نسخه انتخاب‌شده', permissions=['publish'])
    def publish(self, request, queryset):
        if queryset.count() != 1:
            self.message_user(request, 'یک نسخه را انتخاب کنید.', messages.ERROR)
            return
        with transaction.atomic():
            revision = queryset.select_for_update().get()
            if not revision.attachments.exists() or revision.published_at or revision.document.project.status != 'ongoing':
                self.message_user(request, 'انتشار فقط برای نسخه جدید دارای فایل در پروژه فعال ممکن است.', messages.ERROR)
                return
            Revision.objects.filter(document=revision.document, published=True).update(published=False)
            revision.published = True
            revision.published_at = timezone.now()
            revision.published_by = request.user
            revision.save(update_fields=['published', 'published_at', 'published_by'])

    @admin.action(description='لغو انتشار', permissions=['publish'])
    def withdraw(self, request, queryset):
        queryset.update(published=False)


@admin.register(AccessLog)
class AccessLogAdmin(ModelAdmin):
    list_display = ['user', 'attachment', 'action', 'jalali_time']
    search_fields = ['user__username', 'attachment__title']
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False
    @admin.display(description='زمان')
    def jalali_time(self, obj):
        return jdate(obj.created_at, 'datetime')
