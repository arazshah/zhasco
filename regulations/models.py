from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.core.validators import FileExtensionValidator
from django.db import models


DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def document_storage():
    # Keep unpublished documents outside the publicly served MEDIA_ROOT.
    return FileSystemStorage(location=settings.DATA_DIR / "regulations", base_url="/regulations/files/")


def upload_path(instance, filename):
    return f"{uuid4().hex}/{Path(filename).name}"


def validate_document_size(value):
    if value.size > 30 * 1024 * 1024:
        raise ValidationError("حجم فایل نباید بیش از ۳۰ مگابایت باشد.")


def validate_cover_size(value):
    if value.size > 5 * 1024 * 1024:
        raise ValidationError("حجم تصویر نباید بیش از ۵ مگابایت باشد.")


class Regulation(models.Model):
    class Kind(models.TextChoices):
        CIRCULAR = "circular", "بخشنامه"
        REGULATION = "regulation", "آیین‌نامه"
        PUBLICATION = "publication", "نشریه"

    title = models.CharField("عنوان", max_length=250)
    kind = models.CharField("نوع سند", max_length=12, choices=Kind.choices)
    number = models.CharField("شماره سند", max_length=100, db_index=True)
    issued_on = models.DateField("تاریخ ابلاغ", db_index=True)
    summary = models.CharField("شرح کوتاه", max_length=600)
    cover = models.ImageField("تصویر شاخص", storage=document_storage, upload_to=upload_path,
                              blank=True, max_length=255, validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"]), validate_cover_size])
    file = models.FileField("فایل اصلی", storage=document_storage, upload_to=upload_path, max_length=255,
                            validators=[FileExtensionValidator(["pdf", "doc", "docx", "xls", "xlsx"]), validate_document_size])
    is_published = models.BooleanField("منتشر شده", default=False, db_index=True)

    class Meta:
        verbose_name = "بخشنامه / آیین‌نامه / نشریه"
        verbose_name_plural = "بخشنامه، آیین‌نامه و نشریه"
        ordering = ["-issued_on", "-pk"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        self.number = self.number.translate(DIGITS)
        super().save(*args, **kwargs)
