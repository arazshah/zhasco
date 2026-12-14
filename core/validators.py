from django.core.exceptions import ValidationError
from django.core.validators import URLValidator


def validate_navigation_url(value):
    if "\\" in value or any(char.isspace() or ord(char) < 32 for char in value):
        raise ValidationError("نشانی منو معتبر نیست.")
    if value.startswith("/") and not value.startswith("//"):
        return
    URLValidator(schemes=["http", "https"])(value)
