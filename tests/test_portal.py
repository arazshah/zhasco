from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import Client
from portal.models import AccessLog, Attachment, Document, EmployerAccount, Membership, Revision
from projects.models import Project


class PortalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_initial_data', verbosity=0)
        cls.first, cls.second = Project.objects.filter(status='ongoing')[:2]
        cls.first.is_published = False
        cls.first.save()
        users = get_user_model().objects
        cls.customer = users.create_user('customer', password='customer-password')
        cls.other = users.create_user('other', password='other-password')
        cls.admin = users.create_superuser('portal-admin', '', 'admin-password')
        cls.owner = Client.objects.create(name='کارفرمای اول آزمایشی')
        cls.other_owner = Client.objects.create(name='کارفرمای دوم آزمایشی')
        EmployerAccount.objects.create(user=cls.customer, client=cls.owner)
        EmployerAccount.objects.create(user=cls.other, client=cls.other_owner)
        cls.first.employer = cls.owner
        cls.first.save(update_fields=['employer'])
        cls.second.employer = cls.other_owner
        cls.second.save(update_fields=['employer'])
        cls.document = Document.objects.create(project=cls.first, category='letter', title='نامه')
        cls.revision = Revision.objects.create(document=cls.document, title='نامه آزمون', number='۱۲۳', version=1, date=date(2026, 11, 30), published=True, published_at=timezone.now())
        cls.draft = Revision.objects.create(document=cls.document, title='نسخه جدید', version=2, date=date(2026, 11, 30))

    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        settings = override_settings(DATA_DIR=Path(self.directory.name))
        settings.enable()
        self.addCleanup(settings.disable)
        self.file = Attachment(revision=self.revision, title='فایل اصلی')
        self.file.store(SimpleUploadedFile('letter.pdf', b'%PDF-1.4 test'))
        self.file.save()

    def test_authorized_read_and_search(self):
        self.client.force_login(self.customer)
        self.assertContains(self.client.get(reverse('portal:index')), self.first.title)
        for number in ['۱۲۳', '123']:
            self.assertContains(self.client.get(reverse('portal:project', args=[self.first.pk]), {'q': number}), self.revision.title)
        self.assertContains(self.client.get(reverse('portal:detail', args=[self.revision.pk])), self.file.title)
        response = self.client.get(reverse('portal:attachment', args=[self.file.pk]), {'download': '1'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b''.join(response.streaming_content), b'%PDF-1.4 test')
        self.assertEqual(AccessLog.objects.count(), 1)
        self.assertEqual(self.client.get(reverse('portal:detail', args=[self.draft.pk])).status_code, 404)
        self.assertEqual(self.client.get('/media/private_project_files/' + self.file.key).status_code, 404)
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(reverse('portal:index')), self.first.title)

    def test_login_page_and_authentication(self):
        index_url = reverse('portal:index')
        login_url = reverse('portal:login')
        response = self.client.get(index_url, follow=True)
        self.assertContains(response, 'ورود کارفرمایان')
        self.assertEqual(response.redirect_chain, [(f'{login_url}?next={index_url}', 302)])
        credentials = {'username': self.customer.username, 'next': index_url}
        response = self.client.post(login_url, {**credentials, 'password': 'wrong-password'})
        self.assertContains(response, 'ورود کارفرمایان')
        self.assertTrue(response.context['form'].non_field_errors())
        response = self.client.post(login_url, {**credentials, 'password': 'customer-password'}, follow=True)
        self.assertEqual(response.redirect_chain, [(index_url, 302)])
        self.assertContains(response, self.first.title)

    def test_ownership_and_project_lifecycle(self):
        self.client.force_login(self.customer)
        Membership.objects.create(user=self.customer, project=self.second)
        self.assertNotContains(self.client.get(reverse('portal:index')), self.second.title)
        self.first.employer = self.other_owner
        self.first.save(update_fields=['employer'])
        self.assertNotContains(self.client.get(reverse('portal:index')), self.first.title)
        self.assertEqual(self.client.get(reverse('portal:attachment', args=[self.file.pk])).status_code, 404)
        self.client.force_login(self.other)
        self.assertContains(self.client.get(reverse('portal:index')), self.first.title)
        self.first.status = 'completed'
        self.first.save()
        self.assertNotContains(self.client.get(reverse('portal:index')), self.first.title)

    def test_admin_publication(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('admin:portal_revision_add')).status_code, 200)
        self.assertEqual(self.client.get(reverse('admin:portal_revision_change', args=[self.revision.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('admin:projects_project_change', args=[self.first.pk])).status_code, 200)
        file = Attachment(revision=self.draft, title='اصلاحیه')
        file.store(SimpleUploadedFile('revision.pdf', b'%PDF-1.4 revision'))
        file.save()
        self.client.post(reverse('admin:portal_revision_changelist'), {'action': 'publish', '_selected_action': [self.draft.pk]})
        self.draft.refresh_from_db()
        self.revision.refresh_from_db()
        self.assertTrue(self.draft.published)
        self.assertFalse(self.revision.published)

    def test_admin_upload(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse('admin:portal_revision_add'), {
            'document': self.document.pk, 'version': 3, 'title': 'سند جدید', 'date': '۱۴۰۵/۰۹/۰۹',
            'attachments-TOTAL_FORMS': 1, 'attachments-INITIAL_FORMS': 0,
            'attachments-MIN_NUM_FORMS': 0, 'attachments-MAX_NUM_FORMS': 1000,
            'attachments-0-title': 'پیوست', 'attachments-0-upload': SimpleUploadedFile('new.pdf', b'%PDF-1.4 test'),
            '_save': '1',
        })
        self.assertEqual(response.status_code, 302)
        revision = Revision.objects.get(document=self.document, version=3)
        self.assertTrue((Path(self.directory.name) / 'private_project_files' / revision.attachments.get().key).exists())

    def test_create_and_manage_employer_account(self):
        employer = Client.objects.create(name='کارفرمای آزمایشی')
        self.client.force_login(self.admin)
        add_url = reverse('admin:portal_employeraccount_add')
        self.assertContains(self.client.get(add_url, {'client': employer.pk}), 'name="username"')
        self.assertContains(self.client.get(reverse('admin:auth_user_add')), 'name="password1"')
        response = self.client.post(add_url, {
            'client': employer.pk, 'username': 'employer-new', 'password': 'Employer-strong-77!',
            'active': 'on', '_save': '1',
        })
        self.assertEqual(response.status_code, 302)
        account = EmployerAccount.objects.get(client=employer)
        self.assertTrue(account.user.check_password('Employer-strong-77!'))
        self.assertFalse(account.user.is_staff)
        self.assertFalse(account.user.is_superuser)
        self.first.employer = employer
        self.first.save(update_fields=['employer'])
        self.client.force_login(account.user)
        self.assertContains(self.client.get(reverse('portal:index')), self.first.title)
        self.assertNotContains(self.client.get(reverse('portal:index')), self.second.title)
        self.client.force_login(self.admin)
        response = self.client.post(reverse('admin:portal_employeraccount_change', args=[account.pk]), {
            'username': 'employer-new', 'password': '', 'active': 'on', '_save': '1',
        })
        self.assertEqual(response.status_code, 302)
        account.user.refresh_from_db()
        self.assertTrue(account.user.check_password('Employer-strong-77!'))

    def test_project_owner_admin_field(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('admin:projects_project_change', args=[self.first.pk]))
        self.assertContains(response, 'name="employer"')
        self.assertNotContains(response, 'name="client"')

    def test_duplicate_employer_is_rejected(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse('admin:core_client_add'), {
            'name': 'کارفرمای  اول آزمایشی', 'order': 0, '_save': '1',
        })
        self.assertFormError(response.context['adminform'].form, 'name', 'کارفرمایی با این نام ثبت شده است.')
