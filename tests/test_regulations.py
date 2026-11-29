from datetime import date
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

import jdatetime
from django.contrib.auth import get_user_model
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from regulations.models import Regulation


def pdf():
    return SimpleUploadedFile("document.pdf", b"%PDF-1.4\nexample", content_type="application/pdf")


def cover():
    buffer = BytesIO()
    Image.new("RGB", (32, 32)).save(buffer, "PNG")
    return SimpleUploadedFile("cover.png", buffer.getvalue(), content_type="image/png")


class RegulationTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        storage = FileSystemStorage(location=directory.name, base_url="/regulations/files/")
        for field in ("file", "cover"):
            patcher = patch.object(Regulation._meta.get_field(field), "storage", storage)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.public = self.create_document(title="دستورالعمل آبیاری", number="۱۲۳/۴۵", cover=cover(), is_published=True)
        self.draft = self.create_document(title="پیش‌نویس داخلی")
        self.other = self.create_document(title="آیین‌نامه شهرسازی", kind="regulation", issued_on=date(2025, 1, 1), is_published=True)
        self.url = reverse("regulations:list")

    def create_document(self, **kwargs):
        fields = dict(title="سند", kind="circular", number="123/45", issued_on=date(2026, 11, 29), summary="توضیح منابع آب", file=pdf())
        fields.update(kwargs)
        return Regulation.objects.create(**fields)

    def test_navigation_and_archive(self):
        self.assertContains(self.client.get("/"), self.url)
        self.assertContains(self.client.get("/sitemap.xml"), self.url)
        response = self.client.get(self.url)
        self.assertEqual(list(response.context["page"]), [self.public, self.other])
        self.assertContains(response, "دستورالعمل آبیاری")
        self.assertContains(response, "۱۲۳/۴۵")
        self.assertContains(response, "۱۴۰۵")
        self.assertNotContains(response, self.draft.title)

    def test_search_and_filter(self):
        for term in ["آبیاری", "۱۲۳/۴۵", "١٢٣/٤٥", "123/45", "منابع آب"]:
            with self.subTest(term=term):
                result = self.client.get(self.url, {"q": term, "kind": "circular"})
                self.assertEqual(list(result.context["page"]), [self.public])
        self.assertEqual(list(self.client.get(self.url, {"kind": "regulation"}).context["page"]), [self.other])
        self.assertContains(self.client.get(self.url, {"q": "ناموجود"}), "سندی با این جست‌وجو پیدا نشد.")

    def test_pagination_preserves_query(self):
        for i in range(12):
            self.create_document(title=f"سند {i}", is_published=True)
        response = self.client.get(self.url, {"q": "منابع آب", "kind": "circular"})
        self.assertEqual(response.context["page"].paginator.count, 13)
        self.assertContains(response, "kind=circular&amp;page=2")
        self.assertEqual(len(self.client.get(self.url, {"q": "منابع آب", "kind": "circular", "page": 2}).context["page"]), 1)

    def test_file_download_and_cover(self):
        response = self.client.get(self.public.file.url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.4\nexample")
        response = self.client.get(self.public.cover.url)
        self.assertEqual(response["Content-Type"], "image/png")
        response.close()
        self.assertEqual(self.client.get(self.draft.file.url).status_code, 404)
        self.public.is_published = False
        self.public.save()
        self.assertEqual(self.client.get(self.public.file.url).status_code, 404)
        self.assertEqual(self.client.get(self.public.cover.url).status_code, 404)

    def test_admin_creation_and_edit(self):
        user = get_user_model().objects.create_superuser("reg-admin", "", "safe-password")
        self.client.force_login(user)
        add_url = reverse("admin:regulations_regulation_add")
        self.assertEqual(self.client.get(add_url).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin:regulations_regulation_changelist")).status_code, 200)
        data = dict(title="سند اداری", kind="regulation", number="۱۲۳", issued_on="۱۴۰۵/۰۹/۰۸", summary="شرح", file=pdf(), cover=cover(), is_published="on", _save="1")
        response = self.client.post(add_url, data)
        self.assertEqual(response.status_code, 302, getattr(response, "context", None))
        obj = Regulation.objects.get(title="سند اداری")
        self.assertEqual(obj.issued_on, jdatetime.date(1405, 9, 8).togregorian())
        self.assertEqual(obj.number, "123")
        change_url = reverse("admin:regulations_regulation_change", args=[obj.pk])
        self.assertContains(self.client.get(change_url), "1405/09/08")
        data.pop("file")
        data.pop("cover")
        data.pop("is_published")
        data["title"] = "سند ویرایش شده"
        self.assertEqual(self.client.post(change_url, data).status_code, 302)
        obj.refresh_from_db()
        self.assertEqual(obj.title, "سند ویرایش شده")
        self.assertFalse(obj.is_published)
        self.assertTrue(obj.file)
        response = self.client.get(self.draft.file.url)
        self.assertEqual(response.status_code, 200)
        response.close()
        self.assertEqual(self.client.post(reverse("admin:regulations_regulation_delete", args=[obj.pk]), {"post": "yes"}).status_code, 302)
        self.assertFalse(Regulation.objects.filter(pk=obj.pk).exists())

    def test_admin_rejects_invalid_inputs(self):
        from regulations.admin import RegulationForm
        data = dict(title="سند", kind="circular", number="12", issued_on="۱۴۰۵/۱۳/۰۱", summary="شرح")
        form = RegulationForm(data, {"file": SimpleUploadedFile("bad.txt", b"text")})
        self.assertFalse(form.is_valid())
        self.assertIn("issued_on", form.errors)
        self.assertIn("file", form.errors)
