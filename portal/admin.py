from datetime import timedelta

from django import forms
from django.contrib import admin, messages
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.db import models, transaction
from django.urls import path, reverse
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import JsonResponse
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.utils import timezone
from django.utils.html import format_html
from unfold.admin import ModelAdmin, TabularInline
from unfold.widgets import UnfoldAdminTextInputWidget, UnfoldAdminPasswordWidget, UnfoldBooleanWidget

from core.jalali import JalaliAdminMixin
from core.templatetags.zh import jdate
from core.widgets import RichTextWidget
from .forms import DocumentUploadForm, eligible_projects
from .services import can_upload, publish_document
from .models import AccessLog, Attachment, Document, EmployerAccount, Revision, validate_file


class EmployerAccountForm(forms.ModelForm):
    username = forms.CharField(label='نام کاربری', max_length=150, validators=[UnicodeUsernameValidator()], widget=UnfoldAdminTextInputWidget)
    password = forms.CharField(label='رمز عبور', required=False, widget=UnfoldAdminPasswordWidget, help_text='برای حساب جدید الزامی است؛ هنگام ویرایش برای حفظ رمز قبلی خالی بگذارید.')
    active = forms.BooleanField(label='حساب فعال', required=False, initial=True, widget=UnfoldBooleanWidget)

    class Meta:
        model = EmployerAccount
        fields = ['client']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            user = self.instance.user
            self.fields['username'].initial = user.username
            self.fields['active'].initial = user.is_active
            self.fields['client'].disabled = True

    def clean_client(self):
        client = self.cleaned_data['client']
        if not self.instance.pk and client.portal_accounts.exists():
            raise forms.ValidationError('این کارفرما حساب دارد. حساب موجود را ویرایش کنید.')
        return client

    def clean_username(self):
        username = self.cleaned_data['username']
        existing = get_user_model().objects.filter(username=username)
        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.user_id)
        if existing.exists():
            raise forms.ValidationError('این نام کاربری قبلاً ثبت شده است.')
        return username

    def clean(self):
        data = super().clean()
        password = data.get('password')
        if not self.instance.pk and not password:
            self.add_error('password', 'رمز عبور را وارد کنید.')
        if password:
            try:
                password_validation.validate_password(password, get_user_model()(username=data.get('username', '')))
            except forms.ValidationError as exc:
                self.add_error('password', exc)
        return data


@admin.register(EmployerAccount)
class EmployerAccountAdmin(ModelAdmin):
    form = EmployerAccountForm
    fields = ['client', 'username', 'password', 'active']
    list_display = ['client', 'user', 'account_active', 'project_count']
    search_fields = ['client__name', 'user__username']
    list_filter = ['client']

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description='فعال', boolean=True)
    def account_active(self, obj):
        return obj.user.is_active

    @admin.display(description='پروژه‌های فعال')
    def project_count(self, obj):
        return obj.client.owned_projects.filter(status='ongoing').count()

    def save_model(self, request, obj, form, change):
        user = obj.user if change else get_user_model()()
        user.username = form.cleaned_data['username']
        user.is_active = form.cleaned_data['active']
        user.is_staff = False
        user.is_superuser = False
        if form.cleaned_data['password']:
            user.set_password(form.cleaned_data['password'])
        user.save()
        obj.user = user
        super().save_model(request, obj, form, change)

@admin.register(Document)
class DocumentAdmin(ModelAdmin):
    list_display = ['title', 'project', 'category']
    list_filter = ['category', 'project__employer']
    search_fields = ['title', 'project__title', 'project__employer__name', 'revisions__notes']
    list_select_related = ['project', 'project__employer']
    fields = ['project', 'category', 'title']

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.revisions.exists():
            fields = ['project', 'title']
            if not request.user.has_perm('portal.publish_revision'):
                fields.append('category')
            return fields
        return []

    def has_add_permission(self, request):
        return can_upload(request.user)

    def get_urls(self):
        return [path('project-options/', self.admin_site.admin_view(self.project_options), name='portal_document_project_options'), *super().get_urls()]

    def project_options(self, request):
        if not can_upload(request.user):
            raise PermissionDenied
        return JsonResponse({'projects': list(eligible_projects(request.GET.get('employer')).values('id', 'title'))})

    def add_view(self, request, form_url='', extra_context=None):
        if not can_upload(request.user):
            raise PermissionDenied
        form = DocumentUploadForm(request.POST if request.method == 'POST' else None, request.FILES if request.method == 'POST' else None)
        if request.method == 'POST' and form.is_valid():
            try:
                publish_document(user=request.user, **form.cleaned_data)
            except ValidationError as exc:
                form.add_error(None, exc)
            except OSError:
                form.add_error('upload', 'ذخیره فایل انجام نشد. دوباره تلاش کنید.')
            else:
                self.message_user(request, 'سند ثبت شد و در پنل کارفرما قابل مشاهده است.', messages.SUCCESS)
                return redirect('admin:portal_document_changelist')
        context = {**self.admin_site.each_context(request), 'title': 'ثبت سند', 'opts': self.model._meta,
                   'form': form, 'media': self.media, **(extra_context or {})}
        return TemplateResponse(request, 'admin/portal/document/upload.html', context)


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
        return super().has_change_permission(request, obj)

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.published_at:
            return ['title', 'upload', 'file_link']
        return ['file_link']

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj)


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
    formfield_overrides = {models.TextField: {"widget": RichTextWidget}}
    def has_module_permission(self, request):
        return False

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
    def has_module_permission(self, request):
        return False

    list_display = ['user', 'attachment', 'action', 'jalali_time']
    search_fields = ['user__username', 'attachment__title']
    list_filter = ['attachment__revision__document__project']
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False
    @admin.display(description='زمان')
    def jalali_time(self, obj):
        return jdate(obj.created_at, 'datetime')
