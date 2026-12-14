import datetime
from io import BytesIO
from tempfile import TemporaryDirectory

from PIL import Image
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.forms import modelform_factory
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import Client, OrgUnit, Province, TeamMember, ValueItem
from news.models import Post
from projects.admin import ProjectForm
from projects.models import Project
from regulations.models import Regulation


def image_upload(name="chart.png"):
    data = BytesIO()
    Image.new("RGB", (40, 30), "white").save(data, "PNG")
    return SimpleUploadedFile(name, data.getvalue(), content_type="image/png")


class ContentRevisionTests(TestCase):
    def test_home_uses_full_logo_instead_of_slogan(self):
        response = self.client.get("/")
        self.assertContains(response, 'class="hero-logo"')
        self.assertNotContains(response, "هر نقطه‌ای که رنگ دارد")
        self.assertNotContains(response, 'img/logo-bird.png')

    def test_goals_are_short_mid_long_in_document_order(self):
        for kind in ("goal_short", "goal_mid", "goal_long"):
            ValueItem.objects.create(kind=kind, text=kind)
        html = self.client.get("/about/").content.decode()
        self.assertLess(html.index("<h3>کوتاه‌مدت"), html.index("<h3>میان‌مدت"))
        self.assertLess(html.index("<h3>میان‌مدت"), html.index("<h3>بلندمدت"))

    def test_publication_can_be_validated_filtered_and_published(self):
        doc = Regulation(title="نشریه فنی", kind="publication", number="123", issued_on=datetime.date(2026, 12, 1), summary="شرح", file=SimpleUploadedFile("journal.pdf", b"%PDF-1.4 test", content_type="application/pdf"), is_published=True)
        doc.full_clean()
        # The filter test needs metadata only; avoid writing a public fixture file.
        doc.file = "journal.pdf"
        doc.save()
        response = self.client.get("/regulations/?kind=publication")
        self.assertContains(response, "نشریه فنی")
        self.assertContains(response, "بخشنامه، آیین‌نامه و نشریه")
        doc.is_published = False
        doc.save()
        self.assertNotContains(self.client.get("/regulations/?kind=publication"), "نشریه فنی")

    def test_project_accepts_no_service_and_numeric_contract_row(self):
        province = Province.objects.create(name="فارس", slug="fars")
        employer = Client.objects.create(name="کارفرما")
        form = ProjectForm(data={"title": "پروژه بدون حوزه", "province": province.pk, "employer": employer.pk, "status": "ongoing", "contract_row": "0", "is_published": True})
        self.assertTrue(form.is_valid(), form.errors)
        project = form.save()
        self.assertIsNone(project.service_id)
        self.assertEqual(project.contract_row, 0)
        for url in (project.get_absolute_url(), "/projects/", "/api/provinces/fars/", "/"):
            self.assertEqual(self.client.get(url).status_code, 200)
        self.assertContains(self.client.get(project.get_absolute_url()), "ردیف پیمان")
        for value in ("-1", "1.5", "abc"):
            form = ProjectForm(data={"title": "x", "province": province.pk, "employer": employer.pk, "status": "ongoing", "contract_row": value})
            self.assertIn("contract_row", form.errors)

    def test_org_chart_is_uploaded_image_only(self):
        from core.models import OrgChart
        OrgUnit.objects.create(title="واحد قدیمی")
        self.assertNotContains(self.client.get("/about/"), "واحد قدیمی")
        self.assertNotIn(OrgUnit, admin.site._registry)
        with TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            form = modelform_factory(OrgChart, fields=["image"])(data={}, files={"image": image_upload()})
            self.assertTrue(form.is_valid(), form.errors)
            chart = form.save()
            self.assertContains(self.client.get("/about/"), chart.image.url)
        self.assertEqual(OrgUnit.objects.count(), 1)

    def test_team_dates_use_persian_digits(self):
        TeamMember.objects.create(name="همکار", position="مدیر از ١٣٩٠", degree="کارشناسی 1392", university="دانشگاه ۱۳۹۴ تا 1398")
        response = self.client.get("/team/")
        for expected in ("مدیر از ۱۳۹۰", "کارشناسی ۱۳۹۲", "دانشگاه ۱۳۹۴ تا ۱۳۹۸"):
            self.assertContains(response, expected)


class NewsImageTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("editor", "", "test-password")
        self.directory = TemporaryDirectory()
        self.settings_override = override_settings(MEDIA_ROOT=self.directory.name)
        self.settings_override.enable()
        self.addCleanup(self.directory.cleanup)
        self.addCleanup(self.settings_override.disable)

    def upload(self, file):
        return self.client.post(reverse("admin:news_post_upload_image"), {"image": file})

    def test_upload_requires_news_permission(self):
        url = reverse("admin:news_post_upload_image")
        self.assertEqual(self.upload(image_upload()).status_code, 302)
        self.user.is_superuser = False
        self.user.save()
        self.client.force_login(self.user)
        self.assertEqual(self.upload(image_upload()).status_code, 403)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_valid_upload_and_render_with_clickable_link(self):
        self.client.force_login(self.user)
        response = self.upload(image_upload())
        self.assertEqual(response.status_code, 200)
        url = response.json()["url"]
        post = Post.objects.create(title="خبر", body=f'<p>قبل <a href="https://example.com">لینک خبر</a></p><img src="{url}" alt="تصویر خبر"><p>بعد</p>')
        html = self.client.get(post.get_absolute_url()).content.decode()
        self.assertIn('href="https://example.com"', html)
        self.assertIn(f'src="{url}"', html)
        self.assertLess(html.index("قبل"), html.index(url))
        self.assertLess(html.index(url), html.index("بعد"))
        self.assertTrue(default_storage.exists(url.removeprefix("/media/")))
        self.assertContains(self.client.get(reverse("admin:news_post_add")), "news-editor.js")

    def test_invalid_images_and_large_images_are_rejected(self):
        self.client.force_login(self.user)
        for file in (SimpleUploadedFile("fake.png", b"bad", content_type="image/png"), SimpleUploadedFile("x.svg", b'<svg onload="alert(1)"></svg>', content_type="image/svg+xml"), SimpleUploadedFile("large.png", b"x" * (5 * 1024 * 1024 + 1), content_type="image/png")):
            self.assertEqual(self.upload(file).status_code, 400)

    def test_dangerous_news_markup_is_removed(self):
        post = Post.objects.create(title="خبر", body='<p>خبر</p><script>alert(1)</script><img src="javascript:alert(1)" onerror="alert(2)"><a href="javascript:alert(3)">لینک</a>')
        html = self.client.get(post.get_absolute_url()).content.decode()
        self.assertNotIn("javascript:", html)
        self.assertNotIn('onerror=', html)
        self.assertNotIn('alert(', html)
