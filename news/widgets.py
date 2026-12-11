from django.urls import reverse
from unfold.contrib.forms.widgets import WysiwygWidget
from unfold.widgets import UnfoldAdminFileFieldWidget


class NewsEditorWidget(WysiwygWidget):
    template_name = "admin/news/editor.html"

    class Media:
        js = ("js/news-editor.js",)

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["image_picker"] = UnfoldAdminFileFieldWidget(attrs={
            "id": f"{name}-inline-image", "data-news-file": "", "accept": "image/jpeg,image/png,image/webp",
        }).render(f"{name}_inline_image", None)
        context["upload_url"] = reverse("admin:news_post_upload_image")
        return context
