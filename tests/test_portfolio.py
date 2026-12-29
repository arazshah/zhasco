from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.forms import modelform_factory
from django.test import TestCase
from django.urls import reverse

from core.models import NavigationLink, Province, SiteSettings, TeamMember
from projects.models import Project, ServiceArea


class PortfolioTests(TestCase):
    def test_project_contract_row_with_each_digit_script(self):
        province = Province.objects.create(name="فارس", slug="fars")
        service = ServiceArea.objects.create(title="نقشه‌برداری", slug="survey")
        Project.objects.create(title="پروژه آزمایشی", province=province, service=service, contract_row=27)
        Project.objects.create(title="پروژه دیگر", province=province, contract_row=72)
        for query in ("27", "۲۷", "٢٧"):
            response = self.client.get(reverse("projects:list"), {"q": query})
            self.assertContains(response, "ردیف پیمان ۲۷")
            self.assertContains(response, "نقشه‌برداری")
            self.assertNotContains(response, "پروژه دیگر")

    def test_editable_navigation(self):
        self.assertContains(self.client.get("/about/"), 'href="https://postgis.ir"')
        link = NavigationLink.objects.create(title="لینک نمونه", url="/team/")
        response = self.client.get("/about/")
        self.assertContains(response, 'href="/team/" target="_blank" rel="noopener noreferrer">لینک نمونه')
        self.assertNotContains(response, 'href="/projects/" target="_blank"')
        link.is_active = False
        link.save()
        self.assertNotContains(self.client.get("/about/"), "لینک نمونه")
        form_class = modelform_factory(NavigationLink, fields=["title", "url"])
        self.assertIn("url", form_class(data={"title": "عنوان", "url": "//example.com"}).errors)

    def test_resume_downloads_and_member_publication(self):
        site = SiteSettings.load()
        member = TeamMember.objects.create(name="همکار آزمایشی", position="کارشناس", bio="<strong>GIS</strong>")
        self.assertContains(self.client.get("/team/"), member.get_absolute_url())
        self.assertContains(self.client.get(member.get_absolute_url()), "<strong>GIS</strong>", html=True)
        self.assertNotContains(self.client.get("/about/"), "دریافت رزومه شرکت")

        payload = b"%PDF-1.4\nexample"
        with TemporaryDirectory() as directory:
            storage = FileSystemStorage(location=directory)
            company_field = SiteSettings._meta.get_field("resume_pdf")
            member_field = TeamMember._meta.get_field("resume_pdf")
            with patch.object(company_field, "storage", storage), patch.object(member_field, "storage", storage):
                for record, url in [
                    (site, reverse("core:company_resume")),
                    (member, reverse("core:member_resume", args=[member.pk])),
                ]:
                    form_class = modelform_factory(type(record), fields=["resume_pdf"])
                    invalid = form_class(files={"resume_pdf": SimpleUploadedFile("fake.pdf", b"invalid")}, instance=record)
                    self.assertIn("resume_pdf", invalid.errors)
                    form = form_class(files={"resume_pdf": SimpleUploadedFile("resume.pdf", payload)}, instance=record)
                    self.assertTrue(form.is_valid(), form.errors)
                    form.save()
                    response = self.client.get(url)
                    self.assertEqual(response.headers["Content-Type"], "application/pdf")
                    self.assertIn("attachment;", response.headers["Content-Disposition"])
                    self.assertEqual(b"".join(response.streaming_content), payload)
                self.assertContains(self.client.get("/about/"), "دریافت رزومه شرکت")
                member.is_published = False
                member.save()
                self.assertEqual(self.client.get(member.get_absolute_url()).status_code, 404)
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_admin_editor_and_login_copy(self):
        response = self.client.get(reverse("portal:login"))
        self.assertContains(response, "دفتر مرکزی شرکت")
        self.assertNotContains(response, "مسئول پروژه")
        self.assertContains(response, "بازگشت به صفحه اصلی سایت")
        user = get_user_model().objects.create_superuser("portfolio-editor", password="test-password")
        self.client.force_login(user)
        site = SiteSettings.load()
        admin_url = reverse("admin:core_sitesettings_change", args=[site.pk])
        self.assertContains(self.client.get(admin_url), "<trix-editor")
