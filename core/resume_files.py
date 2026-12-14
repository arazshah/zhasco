from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage


def resume_storage():
    return FileSystemStorage(location=settings.DATA_DIR / "resumes")


def validate_pdf(file):
    if file.size > 30 * 1024 * 1024:
        raise ValidationError("حداکثر حجم رزومه ۳۰ مگابایت است.")
    try:
        if Path(file.name).suffix.lower() != ".pdf" or file.read(5) != b"%PDF-":
            raise ValidationError("یک فایل PDF معتبر انتخاب کنید.")
    finally:
        file.seek(0)
