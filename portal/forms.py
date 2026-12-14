from django import forms
from unfold.widgets import UnfoldAdminFileFieldWidget

from core.models import Client
from core.widgets import RichTextWidget
from projects.models import Project
from .models import Document, validate_file


def eligible_projects(employer):
    value = str(employer)
    if len(value) > 19 or not value.isascii() or not value.isdigit() or not 0 < int(value) <= 9223372036854775807:
        return Project.objects.none()
    return Project.objects.filter(
        employer_id=employer, status='ongoing',
        employer__portal_accounts__user__is_active=True,
    ).distinct()


class DocumentFileWidget(UnfoldAdminFileFieldWidget):
    template_name = 'portal/widgets/file_input.html'


class DocumentUploadForm(forms.Form):
    employer = forms.ModelChoiceField(label='کارفرما', queryset=Client.objects.none(), empty_label='کارفرما را انتخاب کنید')
    project = forms.ModelChoiceField(label='پروژه', queryset=Project.objects.none(), empty_label='ابتدا کارفرما را انتخاب کنید')
    category = forms.ChoiceField(label='دسته سند', choices=[('', 'دسته سند را انتخاب کنید'), *Document.NEW_CATEGORIES])
    notes = forms.CharField(label='توضیح', required=False, widget=RichTextWidget())
    upload = forms.FileField(label='بارگذاری فایل', validators=[validate_file], widget=DocumentFileWidget(attrs={'accept': '.pdf,.jpg,.jpeg,.png,.webp'}), help_text='PDF یا تصویر، حداکثر ۳۰ مگابایت')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['employer'].queryset = Client.objects.filter(portal_accounts__user__is_active=True).distinct()
        employer = self.data.get('employer') if self.is_bound else self.initial.get('employer')
        self.fields['project'].queryset = eligible_projects(employer)
        for field in self.fields.values():
            if not isinstance(field.widget, RichTextWidget):
                field.widget.attrs['class'] = 'document-input'
