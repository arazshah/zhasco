from datetime import date, datetime, timezone as utc_timezone
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.jalali import JalaliDateField, JalaliDateTimeField, JalaliDateTextField
from core.templatetags.zh import jdate
from news.models import Post


class JalaliTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("calendar-admin", "", "safe-password")
        self.client.force_login(self.user)

    def test_date_validation_and_digits(self):
        field = JalaliDateField()
        for value in ["۱۴۰۵/۰۱/۰۱", "١٤٠٥/٠١/٠١", "1405-01-01"]:
            self.assertEqual(field.clean(value), date(2026, 3, 21))
        for value in ["1405/12/30", "1405/07/31", "2026/01/01", "1405/13/01"]:
            with self.assertRaises(ValidationError):
                field.clean(value)
        self.assertEqual(field.clean("1403/12/30"), date(2025, 3, 20))
        self.assertEqual(JalaliDateTextField().clean("۱۴۰۵/۱/۱"), "1405/01/01")

    def test_datetime_roundtrip_and_tehran_midnight(self):
        field = JalaliDateTimeField()
        instant = datetime(2026, 3, 20, 21, 0, 5, 123456, tzinfo=utc_timezone.utc)
        self.assertEqual(field.clean(field.prepare_value(instant)), instant)
        self.assertEqual(jdate(instant, "datetime"), "۱۴۰۵/۰۱/۰۱ ۰۰:۳۰")
        self.assertEqual(field.clean("۱۴۰۵/۰۱/۰۱ ۰۰:۳۰"), instant.replace(second=0, microsecond=0))
        with self.assertRaises(ValidationError):
            field.clean("1405/01/01 24:00")

    def test_news_admin_create_edit_and_history(self):
        data = {"title": "خبر شمسی", "summary": "خلاصه", "body": "متن", "is_published": "on",
                "published_at": "۱۴۰۵/۰۱/۰۱ ۰۹:۳۰", "_save": "1"}
        response = self.client.post(reverse("admin:news_post_add"), data)
        self.assertEqual(response.status_code, 302, getattr(response, "context", None))
        obj = Post.objects.get(title=data["title"])
        self.assertEqual(obj.published_at, datetime(2026, 3, 21, 6, tzinfo=utc_timezone.utc))
        change = reverse("admin:news_post_change", args=[obj.pk])
        self.assertContains(self.client.get(change), "1405/01/01 09:30")
        self.assertContains(self.client.get(reverse("admin:news_post_changelist")), "۱۴۰۵/۰۱/۰۱ ۰۹:۳۰")
        self.assertContains(self.client.get(obj.get_absolute_url()), "فروردین")
        self.assertEqual(self.client.post(change, data).status_code, 302)
        history = self.client.get(reverse("admin:news_post_history", args=[obj.pk]))
        self.assertContains(history, jdate(timezone.now(), "short"))

    def test_user_admin_dates(self):
        url = reverse("admin:auth_user_change", args=[self.user.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        form = response.context["adminform"].form
        self.assertIsInstance(form.fields["last_login"], JalaliDateTimeField)
        self.assertIsInstance(form.fields["date_joined"], JalaliDateTimeField)
        self.assertContains(response, jdatetime_value(self.user.date_joined))

    def test_current_jalali_month_filter(self):
        from core.jalali import IssuedOnJalaliFilter
        from django.contrib import admin
        from django.test import RequestFactory
        from regulations.models import Regulation

        def create(day):
            return Regulation.objects.create(title=str(day), kind="circular", number="1",
                                             issued_on=day, summary="شرح", file="file.pdf")

        previous = create(date(2026, 3, 20))
        current = create(date(2026, 3, 21))
        request = RequestFactory().get("/", {"jalali_period": "month"})
        filter_ = IssuedOnJalaliFilter(request, {"jalali_period": ["month"]}, Regulation, admin.site._registry[Regulation])
        with patch("core.jalali.timezone.localdate", return_value=date(2026, 3, 22)):
            result = filter_.queryset(request, Regulation.objects.all())
            self.assertIn(current, result)
            self.assertNotIn(previous, result)


def jdatetime_value(value):
    return JalaliDateTimeField().prepare_value(value).split()[0]
