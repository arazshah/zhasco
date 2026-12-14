from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import User
from django.db import models
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils.html import format_html
from unfold.admin import ModelAdmin
from unfold.forms import UserCreationForm, UserChangeForm, AdminPasswordChangeForm
from unfold.decorators import action, display
from core.jalali import JalaliAdminMixin
from core.templatetags.zh import jdate
from core.widgets import ResumeFileWidget, RichTextWidget


admin.site.unregister(User)


@admin.register(User)
class JalaliUserAdmin(JalaliAdminMixin, UserAdmin, ModelAdmin):
    add_form = UserCreationForm
    form = UserChangeForm
    change_password_form = AdminPasswordChangeForm

from core.models import (Certificate, Client, ContactMessage, NavigationLink, Office, OrgChart, Province, RndResource,
                         SiteSettings, TeamMember, TimelineEvent, ValueItem)


class EditorialAdmin(ModelAdmin):
    formfield_overrides = {models.TextField: {"widget": RichTextWidget}}


class ResumeAdmin(EditorialAdmin):
    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == "resume_pdf":
            kwargs["widget"] = ResumeFileWidget(attrs={"accept": ".pdf,application/pdf"})
        return super().formfield_for_dbfield(db_field, request, **kwargs)


@admin.register(NavigationLink)
class NavigationLinkAdmin(ModelAdmin):
    list_display = ["title", "url", "order", "is_active"]
    list_editable = ["order", "is_active"]
    search_fields = ["title", "url"]


@admin.register(SiteSettings)
class SiteSettingsAdmin(ResumeAdmin):
    fieldsets = [
        ("هویت شرکت", {"fields": ["company_name", "company_name_en", "legal_form", "registration_number",
                                  "founded_year", "tagline", "meta_description"]}),
        ("صفحه اصلی", {"fields": ["hero_title", "hero_text"]}),
        ("رزومه شرکت", {"fields": ["resume_pdf"]}),
        ("متن‌های معرفی", {"fields": ["about_text", "ims_text", "hse_text", "rnd_text"]}),
        ("ارتباط و شبکه‌های اجتماعی", {"fields": ["email", "website", "instagram", "linkedin", "telegram", "eitaa", "whatsapp"]}),
    ]

    def has_add_permission(self, request):
        return not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        obj = SiteSettings.load()
        return HttpResponseRedirect(reverse("admin:core_sitesettings_change", args=[obj.pk]))


@admin.register(Province)
class ProvinceAdmin(ModelAdmin):
    list_display = ["name", "name_en", "project_count"]
    search_fields = ["name", "name_en"]
    fields = ["name", "name_en", "slug", "iso_code", "label_x", "label_y"]
    list_per_page = 40

    @display(description="تعداد پروژه منتشرشده")
    def project_count(self, obj):
        return obj.projects.filter(is_published=True).count()

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Office)
class OfficeAdmin(EditorialAdmin):
    list_display = ["name", "city", "province", "is_headquarters", "order"]
    list_editable = ["order"]
    fieldsets = [
        (None, {"fields": ["name", "city", "province", "is_headquarters", "address", "phones", "fax", "email", "photo", "order"]}),
        ("موقعیت روی نقشه صفحه اصلی (اختیاری)", {"fields": ["map_x", "map_y"], "classes": ["collapse"]}),
    ]


@admin.register(TeamMember)
class TeamMemberAdmin(ResumeAdmin):
    list_display = ["name", "position", "degree", "is_leadership", "is_published", "order"]
    list_editable = ["is_leadership", "is_published", "order"]
    search_fields = ["name", "position"]


@admin.register(OrgChart)
class OrgChartAdmin(ModelAdmin):
    fields = ["image"]

    def has_add_permission(self, request):
        return not OrgChart.objects.exists() and super().has_add_permission(request)

    def changelist_view(self, request, extra_context=None):
        chart = OrgChart.objects.first()
        if chart:
            return HttpResponseRedirect(reverse("admin:core_orgchart_change", args=[chart.pk]))
        return super().changelist_view(request, extra_context)


@admin.register(Certificate)
class CertificateAdmin(EditorialAdmin):
    list_display = ["title", "code", "kind", "is_published", "order"]
    list_editable = ["is_published", "order"]


class ClientForm(forms.ModelForm):
    class Meta:
        model = Client
        fields = "__all__"

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if Client.objects.filter(name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("کارفرمایی با این نام ثبت شده است.")
        return name


@admin.register(Client)
class ClientAdmin(ModelAdmin):
    form = ClientForm
    list_display = ["name", "is_published", "order", "portal_accounts"]
    list_editable = ["is_published", "order"]
    search_fields = ["name"]

    def get_list_display(self, request):
        fields = super().get_list_display(request)
        return fields if request.user.is_superuser else fields[:-1]

    @admin.display(description='حساب کارفرما')
    def portal_accounts(self, obj):
        if obj.portal_accounts.exists():
            return format_html('<a href="{}?client__id__exact={}">حساب کارفرما</a>', reverse('admin:portal_employeraccount_changelist'), obj.pk)
        return format_html('<a href="{}?client={}">تعریف حساب کارفرما</a>', reverse('admin:portal_employeraccount_add'), obj.pk)


@admin.register(ValueItem)
class ValueItemAdmin(ModelAdmin):
    list_display = ["text", "kind", "order"]
    list_editable = ["order"]
    list_filter = ["kind"]
    search_fields = ["text"]


@admin.register(TimelineEvent)
class TimelineEventAdmin(EditorialAdmin):
    list_display = ["year", "title"]


@admin.register(RndResource)
class RndResourceAdmin(ModelAdmin):
    list_display = ["title", "value", "plus", "order"]
    list_editable = ["value", "plus", "order"]


@admin.register(ContactMessage)
class ContactMessageAdmin(EditorialAdmin):
    list_display = ["name", "subject", "phone", "email", "created_display", "ip", "is_read"]
    list_filter = ["is_read"]
    search_fields = ["name", "subject", "message", "phone", "email"]
    readonly_fields = ["name", "phone", "email", "subject", "message", "created_display", "ip"]
    fields = ["name", "phone", "email", "subject", "message", "created_display", "ip", "is_read", "note"]
    actions = ["mark_read"]

    def has_add_permission(self, request):
        return False

    @display(description="زمان (شمسی)", ordering="created_at")
    def created_display(self, obj):
        return jdate(obj.created_at, "datetime")

    @action(description="علامت‌گذاری به‌عنوان خوانده‌شده")
    def mark_read(self, request, queryset):
        queryset.update(is_read=True)


# --- company mailbox ------------------------------------------------------
from django.conf import settings  # noqa: E402
from django.contrib import messages  # noqa: E402
from django.core.exceptions import PermissionDenied  # noqa: E402
from django.http import FileResponse  # noqa: E402
from django.shortcuts import get_object_or_404, redirect, render  # noqa: E402
from django.urls import path  # noqa: E402
from django.utils.html import format_html, format_html_join  # noqa: E402
from django.utils.safestring import mark_safe  # noqa: E402
from unfold.widgets import (UnfoldAdminPasswordWidget,  # noqa: E402
                            UnfoldAdminTextInputWidget)

from core import mail as mailer  # noqa: E402
from core import secrets as secretbox  # noqa: E402
from core.models import MailAttachment, MailMessage, MailSettings, MailSync  # noqa: E402
from io import BytesIO  # noqa: E402


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def clean(self, data, initial=None):
        clean = super().clean
        files = [clean(f, initial) for f in (data or [])]
        try:
            mailer.validate_attachments(files)
        except mailer.MailError as exc:
            raise forms.ValidationError(str(exc)) from exc
        return files


class ComposeForm(forms.Form):
    to = forms.CharField(label="به", widget=UnfoldAdminTextInputWidget(attrs={"dir": "ltr", "placeholder": "name@example.com"}),
                         help_text="چند گیرنده را با ویرگول جدا کنید")
    cc = forms.CharField(label="رونوشت (Cc)", required=False, widget=UnfoldAdminTextInputWidget(attrs={"dir": "ltr"}))
    subject = forms.CharField(label="موضوع", max_length=300, widget=UnfoldAdminTextInputWidget())
    body = forms.CharField(label="متن", widget=RichTextWidget())
    attachments = MultipleFileField(label="فایل‌های پیوست", required=False, widget=MultipleFileInput())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["attachments"].help_text = (
            f"حداکثر {settings.MAIL_ATTACHMENT_MAX_COUNT} فایل، مجموعاً {settings.MAIL_ATTACHMENT_MAX_MB} مگابایت."
        )

    def clean_to(self):
        for a in [x for x in self.cleaned_data["to"].replace(";", ",").split(",") if x.strip()]:
            forms.EmailField().clean(a.strip())
        return self.cleaned_data["to"]


@admin.register(MailMessage)
class MailMessageAdmin(ModelAdmin):
    list_display = ["subject_col", "party", "when", "kind", "read_flag"]
    list_filter = ["direction", "is_read"]
    list_filter_submit = True
    search_fields = ["subject", "from_addr", "from_name", "to_addrs", "body_text"]
    actions_list = ["sync_inbox", "new_mail"]
    actions = ["mark_read", "mark_unread"]
    list_per_page = 30
    readonly_fields = ["kind", "party_full", "to_addrs", "when", "attach", "body_view", "reply_link", "error"]
    fields = ["kind", "party_full", "to_addrs", "when", "attach", "body_view", "error", "reply_link"]

    def has_add_permission(self, request):
        return False

    def changelist_view(self, request, extra_context=None):
        if request.method == "GET" and not request.GET and mailer.configured() and mailer.stale():
            try:
                mailer.sync_inbox()
            except mailer.MailError as exc:
                messages.warning(request, str(exc))
        elif not mailer.configured() and request.method == "GET":
            messages.warning(request, mark_safe(f'برای فعال‌شدن ایمیل، رمز صندوق را در <a href="{reverse("admin:core_mailsettings_changelist")}"><b>تنظیمات ایمیل</b></a> وارد کنید.'))
        return super().changelist_view(request, extra_context)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        MailMessage.objects.filter(pk=object_id, is_read=False).update(is_read=True)
        return super().change_view(request, object_id, form_url, extra_context)

    @display(description="موضوع")
    def subject_col(self, obj):
        return obj.subject or "(بدون موضوع)"

    @display(description="طرف مقابل")
    def party(self, obj):
        return obj.to_addrs if obj.direction == "out" else (obj.from_name or obj.from_addr)

    @display(description="طرف مقابل")
    def party_full(self, obj):
        return f"{obj.from_name} <{obj.from_addr}>" if obj.from_name else obj.from_addr

    @display(description="تاریخ (شمسی)", ordering="sent_at")
    def when(self, obj):
        return jdate(obj.sent_at, "datetime")

    @display(description="نوع", label={"دریافتی": "info", "ارسالی": "success"})
    def kind(self, obj):
        return obj.get_direction_display()

    @display(description="وضعیت", boolean=True)
    def read_flag(self, obj):
        return obj.is_read

    @display(description="پیوست")
    def attach(self, obj):
        if obj.direction == "out" and obj.has_attachments:
            return format_html_join(
                mark_safe("<br>"), '<a href="{}">{}</a> ({} KB)',
                ((reverse("admin:core_mailmessage_attachment", args=[a.pk]), a.filename, round(a.size / 1024, 1))
                 for a in obj.attachments.defer("content")),
            )
        return "دارد (برای دیدن پیوست از وب‌میل چابکان استفاده کنید)" if obj.has_attachments else "ندارد"

    @display(description="متن ایمیل")
    def body_view(self, obj):
        if obj.body_html:
            return mark_safe(f'<div dir="auto" style="max-width:820px;line-height:1.9">{obj.body_html}</div>')
        return format_html('<pre dir="auto" style="white-space:pre-wrap;font-family:inherit;max-width:820px;line-height:1.9">{}</pre>',
                           obj.body_text)

    @display(description="اقدام")
    def reply_link(self, obj):
        if obj.direction == "in":
            return format_html('<a class="font-semibold text-primary-600" href="{}?reply={}">پاسخ دادن ←</a>',
                               reverse("admin:core_mailmessage_compose"), obj.pk)
        return "—"

    @action(description="دریافت ایمیل‌های جدید", url_path="sync-inbox", icon="sync")
    def sync_inbox(self, request):
        try:
            n = mailer.sync_inbox()
            messages.success(request, f"{n} ایمیل جدید دریافت شد." if n else "ایمیل جدیدی وجود ندارد.")
        except mailer.MailError as exc:
            messages.error(request, str(exc))
        return redirect("admin:core_mailmessage_changelist")

    @action(description="نوشتن ایمیل جدید", url_path="new-mail", icon="edit", variant="primary")
    def new_mail(self, request):
        return redirect("admin:core_mailmessage_compose")

    @admin.action(description="علامت‌گذاری به‌عنوان خوانده‌شده")
    def mark_read(self, request, queryset):
        queryset.update(is_read=True)

    @admin.action(description="علامت‌گذاری به‌عنوان خوانده‌نشده")
    def mark_unread(self, request, queryset):
        queryset.update(is_read=False)

    def get_urls(self):
        return [
            path("write/", self.admin_site.admin_view(self.compose_view), name="core_mailmessage_compose"),
            path("attachment/<int:pk>/", self.admin_site.admin_view(self.download_attachment), name="core_mailmessage_attachment"),
        ] + super().get_urls()

    def download_attachment(self, request, pk):
        if not self.has_view_or_change_permission(request):
            raise PermissionDenied
        attachment = get_object_or_404(MailAttachment.objects.select_related("message"), pk=pk, message__direction="out")
        if not self.has_view_or_change_permission(request, attachment.message):
            raise PermissionDenied
        return FileResponse(BytesIO(attachment.content), as_attachment=True, filename=attachment.filename,
                            content_type="application/octet-stream")

    def compose_view(self, request):
        if not self.has_change_permission(request):
            raise PermissionDenied
        initial = {}
        reply = MailMessage.objects.filter(pk=request.GET.get("reply"), direction="in").first()
        if reply:
            quoted = "\n".join("> " + ln for ln in reply.body_text.splitlines()[:40])
            subj = reply.subject if reply.subject.lower().startswith("re:") else f"Re: {reply.subject}"
            initial = {"to": reply.from_addr, "subject": subj, "body": f"\n\n\n--- پیام اصلی از {reply.from_addr} ---\n{quoted}"}
        form = ComposeForm(request.POST if request.method == "POST" else None, request.FILES or None, initial=initial)
        if request.method == "POST" and form.is_valid():
            d = form.cleaned_data
            try:
                mailer.send(d["to"], d["subject"], d["body"], d["cc"], attachments=d["attachments"])
                messages.success(request, "ایمیل ارسال شد.")
                return redirect("admin:core_mailmessage_changelist")
            except mailer.MailError as exc:
                messages.error(request, str(exc))
        ctx = {**self.admin_site.each_context(request), "title": "نوشتن ایمیل", "form": form,
               "configured": mailer.configured(), "opts": self.model._meta}
        return render(request, "admin/core/mail_compose.html", ctx)


class MailSettingsForm(forms.ModelForm):
    password = forms.CharField(
        label="رمز ایمیل", required=False, strip=False,
        widget=UnfoldAdminPasswordWidget(render_value=False, attrs={"autocomplete": "new-password", "dir": "ltr"}),
        help_text="رمز صندوق info@zhasco.ir در چابکان. به‌صورت رمزنگاری‌شده ذخیره می‌شود و هرگز دوباره نمایش داده نمی‌شود. "
                  "برای نگه‌داشتن رمز فعلی این فیلد را خالی بگذارید.")

    class Meta:
        model = MailSettings
        fields = ["user", "from_name", "imap_host", "imap_port", "smtp_host", "smtp_port"]


@admin.register(MailSettings)
class MailSettingsAdmin(ModelAdmin):
    form = MailSettingsForm
    fieldsets = [
        ("حساب ایمیل", {"fields": ["user", "password", "from_name", "status"]}),
        ("سرورها (معمولاً نیاز به تغییر ندارد)", {"fields": [("imap_host", "imap_port"), ("smtp_host", "smtp_port")]}),
    ]
    readonly_fields = ["status"]

    # contains a credential: superusers only
    def has_module_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    has_change_permission = has_view_permission

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        return HttpResponseRedirect(reverse("admin:core_mailsettings_change", args=[MailSettings.load().pk]))

    @display(description="وضعیت رمز")
    def status(self, obj):
        if obj.has_password:
            return "رمز ذخیره شده است"
        return "رمز هنوز وارد نشده است" + (" (از متغیر محیطی MAIL_PASSWORD استفاده می‌شود)" if mailer.configured() else "")

    def save_model(self, request, obj, form, change):
        new_password = form.cleaned_data.get("password")
        if new_password:
            obj.password_encrypted = secretbox.encrypt(new_password)
        super().save_model(request, obj, form, change)
        ok, text = mailer.test_connection()
        (messages.success if ok else messages.warning)(request, text)
        if not ok and mailer.configured():
            messages.info(request, "اطلاعات ذخیره شد؛ نشانی، رمز و سرورها را بررسی کنید.")
