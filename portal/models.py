from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from PIL import Image

from core.jalali import DIGITS


def validate_file(file):
    if file.size > 30 * 1024 * 1024:
        raise ValidationError("حداکثر حجم فایل ۳۰ مگابایت است.")
    suffix = Path(file.name).suffix.lower()
    try:
        if suffix == '.pdf' and file.read(5) == b'%PDF-':
            return
        file.seek(0)
        with Image.open(file) as image:
            if image.format != {'.jpg': 'JPEG', '.jpeg': 'JPEG', '.png': 'PNG', '.webp': 'WEBP'}.get(suffix):
                raise ValueError
            image.verify()
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ValidationError("فقط PDF و تصویر معتبر پذیرفته می‌شود.")
    finally:
        file.seek(0)


class Membership(models.Model):
    project = models.ForeignKey('projects.Project', on_delete=models.CASCADE, related_name='portal_memberships', verbose_name='پروژه')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, verbose_name='نماینده')
    active = models.BooleanField('دسترسی فعال', default=True)

    class Meta:
        verbose_name = 'نماینده پروژه'
        verbose_name_plural = 'نمایندگان پروژه'
        constraints = [models.UniqueConstraint(fields=['project', 'user'], name='unique_portal_membership')]

    def __str__(self):
        return f'{self.project} — {self.user}'


class EmployerAccount(models.Model):
    client = models.ForeignKey('core.Client', on_delete=models.PROTECT, related_name='portal_accounts', verbose_name='کارفرما')
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='employer_account', verbose_name='حساب کاربری')

    class Meta:
        verbose_name = 'حساب کارفرما'
        verbose_name_plural = 'حساب‌های کارفرمایان'

    def __str__(self):
        return f'{self.client} — {self.user}'


class Document(models.Model):
    NEW_CATEGORIES = [('contract', 'قرارداد'), ('guarantee', 'تضامین'),
                      ('statement_consultant', 'صورت‌وضعیت مشاور'), ('statement_contractor', 'صورت‌وضعیت پیمانکار'),
                      ('minutes', 'صورت‌جلسات'), ('incoming', 'مکاتبات ورودی'), ('outgoing', 'مکاتبات خروجی')]
    CATEGORY = [*NEW_CATEGORIES, ('letter', 'مکاتبات (آرشیو قبلی)'),
                ('other', 'صورت‌جلسات و سایر مدارک (آرشیو قبلی)'),
                ('legacy_contract', 'قرارداد و تضامین (آرشیو قبلی)'),
                ('legacy_statement', 'صورت‌وضعیت‌ها (آرشیو قبلی)')]
    project = models.ForeignKey('projects.Project', on_delete=models.PROTECT, related_name='portal_documents', verbose_name='پروژه')
    category = models.CharField('دسته', max_length=20, choices=CATEGORY)
    title = models.CharField('عنوان پرونده', max_length=250)
    related = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, verbose_name='پرونده مرتبط')

    class Meta:
        verbose_name = 'سند پرونده'
        verbose_name_plural = 'اسناد پرونده'

    def clean(self):
        if self.related_id and (self.related_id == self.pk or self.related.project_id != self.project_id):
            raise ValidationError({'related': 'پرونده مرتبط باید از همین پروژه باشد.'})

    def __str__(self):
        return f'{self.project} — {self.title}'


class Revision(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name='revisions', verbose_name='پرونده')
    version = models.PositiveIntegerField('نسخه')
    title = models.CharField('عنوان سند/موضوع', max_length=250)
    kind = models.CharField('نوع مدرک', max_length=120, blank=True)
    number = models.CharField('شماره سند', max_length=120, blank=True)
    date = models.DateField('تاریخ سند', null=True, blank=True)
    direction = models.CharField('جهت مکاتبه', max_length=10, choices=[('incoming', 'وارده'), ('outgoing', 'صادره')], blank=True)
    sender = models.CharField('فرستنده', max_length=200, blank=True)
    recipient = models.CharField('گیرنده', max_length=200, blank=True)
    reference = models.CharField('شماره ثبت/مرجع', max_length=120, blank=True)
    period = models.CharField('دوره کارکرد', max_length=120, blank=True)
    state = models.CharField('وضعیت رسیدگی', max_length=120, blank=True)
    bank = models.CharField('بانک صادرکننده', max_length=120, blank=True)
    due_date = models.DateField('سررسید ضمانت‌نامه/پاسخ', null=True, blank=True)
    amounts = models.TextField('مبالغ و واحد پول', blank=True)
    notes = models.TextField('شرح', blank=True)
    published = models.BooleanField('نسخه جاری منتشرشده', default=False, editable=False)
    published_at = models.DateTimeField('زمان انتشار', null=True, editable=False)
    created_at = models.DateTimeField('زمان ثبت', auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+', editable=False)
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+', editable=False)

    class Meta:
        verbose_name = 'نسخه سند'
        verbose_name_plural = 'نسخه‌های اسناد'
        constraints = [models.UniqueConstraint(fields=['document', 'version'], name='unique_document_version'), models.UniqueConstraint(fields=['document'], condition=models.Q(published=True), name='unique_published_revision')]
        permissions = [('publish_revision', 'انتشار نسخه سند برای کارفرما')]
        ordering = ['-pk']

    def save(self, *args, **kwargs):
        self.number = self.number.translate(DIGITS)
        self.reference = self.reference.translate(DIGITS)
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.title} — {self.version}'


class Attachment(models.Model):
    revision = models.ForeignKey(Revision, on_delete=models.CASCADE, related_name='attachments')
    title = models.CharField('عنوان فایل', max_length=200)
    key = models.CharField(max_length=100, editable=False)
    filename = models.CharField(max_length=255, editable=False)

    class Meta:
        verbose_name = 'فایل سند'
        verbose_name_plural = 'فایل‌های سند'

    def store(self, file):
        validate_file(file)
        self.filename = Path(file.name).name
        self.key = uuid4().hex + Path(self.filename).suffix.lower()
        directory = settings.DATA_DIR / 'private_project_files'
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / self.key).open('xb') as target:
            for chunk in file.chunks():
                target.write(chunk)


class AccessLog(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    attachment = models.ForeignKey(Attachment, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=20)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'سابقه دسترسی'
        verbose_name_plural = 'سوابق دسترسی'


@receiver(post_delete, sender=Attachment)
def remove_attachment_file_after_delete(sender, instance, **kwargs):
    """Remove private upload only after the database deletion commits."""
    if instance.key:
        path = settings.DATA_DIR / 'private_project_files' / instance.key
        transaction.on_commit(lambda: path.unlink(missing_ok=True))
