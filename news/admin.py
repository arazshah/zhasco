from django.contrib import admin
from django.db import models
from unfold.admin import ModelAdmin
from unfold.contrib.forms.widgets import WysiwygWidget

from news.models import Post
from core.jalali import JalaliAdminMixin
from core.templatetags.zh import jdate


@admin.register(Post)
class PostAdmin(JalaliAdminMixin, ModelAdmin):
    list_display = ["title", "published_display", "is_published"]
    list_editable = ["is_published"]
    search_fields = ["title", "summary"]
    list_filter = ["is_published"]
    formfield_overrides = {models.TextField: {"widget": WysiwygWidget}}
    fields = ["title", "summary", "cover", "body", "published_at", "is_published"]

    @admin.display(description="زمان انتشار (شمسی)", ordering="published_at")
    def published_display(self, obj):
        return jdate(obj.published_at, "datetime")
