from io import BytesIO
from uuid import uuid4

from PIL import Image, UnidentifiedImageError
from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.http import JsonResponse, HttpResponseNotAllowed
from django.urls import path

from django.contrib import admin
from django.db import models
from unfold.admin import ModelAdmin

from news.models import Post
from news.widgets import NewsEditorWidget
from core.jalali import JalaliAdminMixin
from core.templatetags.zh import jdate


@admin.register(Post)
class PostAdmin(JalaliAdminMixin, ModelAdmin):
    list_display = ["title", "published_display", "is_published"]
    list_editable = ["is_published"]
    search_fields = ["title", "summary"]
    list_filter = ["is_published"]
    formfield_overrides = {models.TextField: {"widget": NewsEditorWidget}}
    fields = ["title", "summary", "cover", "body", "published_at", "is_published"]

    @admin.display(description="زمان انتشار (شمسی)", ordering="published_at")
    def published_display(self, obj):
        return jdate(obj.published_at, "datetime")

    def get_urls(self):
        return [path("upload-image/", self.admin_site.admin_view(self.upload_image),
                     name="news_post_upload_image")] + super().get_urls()

    def upload_image(self, request):
        if not (self.has_add_permission(request) or self.has_change_permission(request)):
            raise PermissionDenied
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        file = request.FILES.get("image")
        if not file or file.size > 5 * 1024 * 1024:
            return JsonResponse({"error": "تصویر معتبر تا ۵ مگابایت انتخاب کنید."}, status=400)
        try:
            forms.ImageField().clean(file)
            file.seek(0)
            with Image.open(file) as image:
                formats = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}
                if image.format not in formats:
                    raise ValidationError("فرمت تصویر مجاز نیست.")
                extension = formats[image.format]
                output = BytesIO()
                image.save(output, format=image.format)
            name = default_storage.save(f"news/inline/{uuid4().hex}{extension}", ContentFile(output.getvalue()))
        except (ValidationError, UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
            return JsonResponse({"error": "تصویر JPG، PNG یا WebP معتبر انتخاب کنید."}, status=400)
        return JsonResponse({"url": default_storage.url(name)})
