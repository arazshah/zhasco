from django.forms import ClearableFileInput
from django.utils.html import format_html_join
from unfold.contrib.forms.widgets import WysiwygWidget

from core.templatetags.zh import clean_html


class RichTextWidget(WysiwygWidget):
    template_name = "admin/widgets/rich_text.html"

    class Media:
        css = {"all": ("css/rich-text-editor.css",)}
        js = ("js/rich-text-editor.js",)

    def format_value(self, value):
        if value and "<" not in value:
            return "".join((clean_html(value), ""))
        return super().format_value(value)


class ServiceListWidget(RichTextWidget):
    def format_value(self, value):
        if value and "<" not in value:
            items = format_html_join("", "<li>{}</li>", ((line,) for line in value.splitlines() if line.strip()))
            return f"<ul>{items}</ul>"
        return super().format_value(value)


class ResumeFileWidget(ClearableFileInput):
    template_name = "admin/widgets/resume_file.html"
