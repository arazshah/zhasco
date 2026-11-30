from datetime import timedelta
from urllib.parse import urlencode

from django import forms
from django.contrib import admin, messages
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.db import transaction
from django.db.models import Q
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html
from unfold.admin import ModelAdmin, TabularInline
from unfold.widgets import UnfoldAdminTextInputWidget, UnfoldAdminPasswordWidget, UnfoldAdminCheckboxSelectMultipleWidget, UnfoldBooleanWidget

from core.jalali import JalaliAdminMixin
from core.templatetags.zh import jdate
from .models import AccessLog, Attachment, Document, EmployerAccount, Membership, Revision, validate_file
from projects.models import Project
from core.models import Client


class EmployerProjectChoice(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj):
        return f'{obj.client} — {obj.title}'


class EmployerAccountForm(forms.ModelForm):
    username = forms.CharField(label='نام کاربری', max_length=150, validators=[UnicodeUsernameValidator()], widget=UnfoldAdminTextInputWidget)
    password = forms.CharField(label='رمز عبور', required=False, widget=UnfoldAdminPasswordWidget, help_text='برای حساب جدید الزامی است؛ هنگام ویرایش برای حفظ رمز قبلی خالی بگذارید.')
    active = forms.BooleanField(label='حساب فعال', required=False, initial=True, widget=UnfoldBooleanWidget)
    projects = EmployerProjectChoice(label='پروژه‌های مجاز در حال اجرا', queryset=Project.objects.none(), required=False, widget=UnfoldAdminCheckboxSelectMultipleWidget, help_text='فقط پروژه‌های انتخاب‌شده برای این حساب قابل مشاهده هستند. نام کارفرمای هر پروژه کنار عنوان آمده است.')

    class Meta:
        model = EmployerAccount
        fields = ['client']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['projects'].queryset = Project.objects.filter(status='ongoing').order_by('client', 'title')
        if self.instance.pk:
            user = self.instance.user
            self.fields['username'].initial = user.username
            self.fields['active'].initial = user.is_active
            self.fields['projects'].initial = Membership.objects.filter(user=user, active=True, project__status='ongoing').values_list('project_id', flat=True)
            self.fields['client'].disabled = True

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
    fields = ['client', 'username', 'password', 'active', 'projects']
    list_display = ['client', 'user', 'account_active', 'project_count']
    search_fields = ['client__name', 'user__username']
    list_filter = ['client']

    def get_urls(self):
        return [path('workspace/', self.admin_site.admin_view(self.workspace), name='portal_workspace')] + super().get_urls()

    def workspace(self, request):
        if not request.user.is_superuser:
            raise PermissionDenied

        def url(name, args=None, **params):
            result = reverse(f'admin:{name}', args=args)
            return f'{result}?{urlencode(params)}' if params else result

        def selected(queryset, key):
            value = request.GET.get(key, '')
            return queryset.filter(pk=int(value)).first() if value.isascii() and value.isdecimal() and len(value) <= 18 else None

        clients = Client.objects.all().order_by('name', 'pk')
        client = selected(clients, 'client')
        projects = Project.objects.none()
        if client:
            projects = Project.objects.filter(Q(client=client.name) | Q(portal_memberships__user__employer_account__client=client)).distinct().order_by('title')
        project = selected(projects, 'project')
        tabs = [('employer', 'کارفرما'), ('projects', 'پروژه‌ها'), ('accounts', 'حساب‌های کاربری'), ('members', 'نمایندگان و دسترسی‌ها'), ('documents', 'پرونده اسناد'), ('revisions', 'نسخه‌ها و انتشار'), ('logs', 'سوابق دسترسی')]
        tab = request.GET.get('tab', 'employer')
        if tab not in dict(tabs):
            tab = 'employer'
        tab_links = [(key, label, url('portal_workspace', client=client.pk if client else '', project=project.pk if project else '', tab=key)) for key, label in tabs]
        actions = []
        frame_url = ''
        if tab == 'employer':
            frame_url = url('core_client_change', [client.pk]) if client else url('core_client_changelist')
            actions = [('فهرست کارفرمایان', url('core_client_changelist')), ('ثبت کارفرما', url('core_client_add'))]
        elif client and tab == 'accounts':
            frame_url = url('portal_employeraccount_changelist', client__id__exact=client.pk)
            actions = [('ساخت حساب و تخصیص پروژه', url('portal_employeraccount_add', client=client.pk, _changelist_filters=urlencode({'client__id__exact': client.pk})))]
        elif client and tab == 'projects':
            frame_url = url('projects_project_change', [project.pk]) if project else ''
            actions = [('ثبت پروژه جدید', url('projects_project_add', client=client.name))]
            if project:
                actions.insert(0, ('ویرایش پروژه', frame_url))
        elif project and tab == 'members':
            frame_url = url('portal_membership_changelist', project__id__exact=project.pk)
            actions = [('افزودن نماینده', url('portal_membership_add', project=project.pk, _changelist_filters=urlencode({'project__id__exact': project.pk})))]
        elif project and tab == 'documents':
            frame_url = url('portal_document_changelist', project__id__exact=project.pk)
            actions = [('ثبت پرونده سند', url('portal_document_add', project=project.pk, _changelist_filters=urlencode({'project__id__exact': project.pk})))]
        elif project and tab == 'revisions':
            frame_url = url('portal_revision_changelist', document__project__id__exact=project.pk)
            actions = [('پرونده‌ها و ثبت نسخه', url('portal_document_changelist', project__id__exact=project.pk))]
        elif project and tab == 'logs':
            frame_url = url('portal_accesslog_changelist', attachment__revision__document__project__id__exact=project.pk)
        step = [key for key, _ in tabs].index(tab)
        context = {**self.admin_site.each_context(request), 'title': 'مدیریت پرتال کارفرمایان', 'clients': clients,
                   'selected_client': client, 'projects': projects, 'selected_project': project, 'tab': tab,
                   'tabs': tab_links, 'actions': actions, 'frame_url': frame_url,
                   'previous_step': tab_links[step - 1] if step else None,
                   'next_step': tab_links[step + 1] if step + 1 < len(tab_links) else None}
        return render(request, 'admin/portal/workspace.html', context)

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
        return Membership.objects.filter(user=obj.user, active=True, project__status='ongoing').count()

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

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        user = form.instance.user
        projects = form.cleaned_data['projects']
        Membership.objects.filter(user=user, project__status='ongoing').exclude(project__in=projects).update(active=False)
        for project in projects:
            Membership.objects.update_or_create(user=user, project=project, defaults={'active': True})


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
    list_filter = ['active', 'project']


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
