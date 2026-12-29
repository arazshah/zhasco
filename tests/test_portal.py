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

    def test_document_deletion_removes_private_files_and_preserves_access_history(self):
        log = AccessLog.objects.create(user=self.customer, attachment=self.file, action='download')
        path = Path(self.directory.name) / 'private_project_files' / self.file.key
        self.assertTrue(path.exists())
        with self.captureOnCommitCallbacks(execute=True):
            self.document.delete()
        self.assertFalse(path.exists())
        log.refresh_from_db()
        self.assertIsNone(log.attachment_id)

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

    def upload_data(self, **overrides):
        data = {'employer': self.owner.pk, 'project': self.first.pk, 'category': 'guarantee',
                'notes': 'تضمین انجام تعهدات', 'upload': SimpleUploadedFile('guarantee.pdf', b'%PDF-1.4 guarantee')}
        return {**data, **overrides}

    def test_simple_upload_publishes_without_date(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse('admin:portal_document_add'), self.upload_data())
        self.assertEqual(response.status_code, 302)
        revision = Revision.objects.get(document__category='guarantee')
        self.assertTrue(revision.published)
        self.assertEqual(revision.notes, 'تضمین انجام تعهدات')
        self.assertIsNone(revision.date)
        self.assertEqual(revision.created_by, self.admin)
        attachment = revision.attachments.get()
        self.client.force_login(self.customer)
        listing = self.client.get(reverse('portal:project', args=[self.first.pk]))
        self.assertContains(listing, 'تضمین انجام تعهدات')
        self.assertContains(listing, reverse('portal:attachment', args=[attachment.pk]) + '?download=1')
        response = self.client.get(reverse('portal:attachment', args=[attachment.pk]))
        self.assertEqual(b''.join(response.streaming_content), b'%PDF-1.4 guarantee')
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('portal:attachment', args=[attachment.pk])).status_code, 404)

    def test_simple_upload_rejects_foreign_project_and_invalid_file(self):
        self.client.force_login(self.admin)
        initial = Document.objects.count()
        for overrides in [{'project': self.second.pk}, {'upload': SimpleUploadedFile('bad.pdf', b'not a PDF')}]:
            response = self.client.post(reverse('admin:portal_document_add'), self.upload_data(**overrides))
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context['form'].errors)
            self.assertEqual(Document.objects.count(), initial)

    def test_project_options_require_permission_and_only_show_related_projects(self):
        url = '/admin/portal/document/project-options/'
        self.client.force_login(self.admin)
        response = self.client.get(url, {'employer': self.owner.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([p['id'] for p in response.json()['projects']], [self.first.pk])
        self.assertEqual(self.client.get(url, {'employer': 'invalid'}).json()['projects'], [])
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(url, {'employer': self.owner.pk}).status_code, 302)

    def test_upload_requires_publication_permission(self):
        from django.contrib.auth.models import Permission
        staff = get_user_model().objects.create_user('upload-staff', is_staff=True)
        staff.user_permissions.set(Permission.objects.filter(content_type__app_label='portal', codename__in=['add_document', 'add_revision', 'add_attachment']))
        self.client.force_login(staff)
        response = self.client.post(reverse('admin:portal_document_add'), self.upload_data())
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Document.objects.filter(category='guarantee').exists())

    def test_panel_has_direct_files_and_no_date_controls(self):
        self.client.force_login(self.customer)
        response = self.client.get(reverse('portal:project', args=[self.first.pk]))
        self.assertContains(response, reverse('portal:attachment', args=[self.file.pk]) + '?download=1')
        self.assertNotContains(response, 'name="from"')
        self.assertNotContains(response, 'name="to"')
        self.assertContains(response, 'مکاتبات ورودی')
        detail = self.client.get(reverse('portal:detail', args=[self.revision.pk]))
        self.assertNotContains(detail, '<dt>تاریخ</dt>')

    def test_inactive_accounts_and_completed_projects_cannot_receive_uploads(self):
        self.client.force_login(self.admin)
        self.customer.is_active = False
        self.customer.save(update_fields=['is_active'])
        response = self.client.post(reverse('admin:portal_document_add'), self.upload_data())
        self.assertIn('employer', response.context['form'].errors)
        self.customer.is_active = True
        self.customer.save(update_fields=['is_active'])
        self.first.status = 'completed'
        self.first.save(update_fields=['status'])
        response = self.client.post(reverse('admin:portal_document_add'), self.upload_data())
        self.assertIn('project', response.context['form'].errors)
        self.assertFalse(Document.objects.filter(category='guarantee').exists())

    def test_failed_database_save_cleans_private_file_and_document(self):
        from unittest.mock import patch
        from portal.services import publish_document
        initial_documents = Document.objects.count()
        directory = Path(self.directory.name) / 'private_project_files'
        initial_files = set(directory.iterdir())
        with patch.object(Attachment, 'save', side_effect=RuntimeError('database save failed')):
            with self.assertRaises(RuntimeError):
                publish_document(user=self.admin, employer=self.owner, project=self.first, category='contract',
                                 notes='', upload=SimpleUploadedFile('failed.pdf', b'%PDF-1.4 failed'))
        self.assertEqual(Document.objects.count(), initial_documents)
        self.assertEqual(set(directory.iterdir()), initial_files)

    def test_split_statement_categories_and_legacy_documents_remain_available(self):
        self.client.force_login(self.admin)
        for category in ['contract', 'guarantee', 'statement_consultant', 'statement_contractor', 'minutes', 'incoming', 'outgoing']:
            response = self.client.post(reverse('admin:portal_document_add'), self.upload_data(category=category))
            self.assertEqual(response.status_code, 302)
        self.client.force_login(self.customer)
        response = self.client.get(reverse('portal:project', args=[self.first.pk]), {'category': 'letter'})
        self.assertContains(response, self.revision.title)
        self.assertContains(response, 'مکاتبات (آرشیو قبلی)')
        response = self.client.get(reverse('portal:project', args=[self.first.pk]), {'category': 'guarantee', 'q': 'تعهدات'})
        self.assertEqual(len(response.context['revisions']), 1)

    def test_anonymous_cannot_read_private_file(self):
        response = self.client.get(reverse('portal:attachment', args=[self.file.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/portal/login/', response.url)

    def test_simple_upload_form_renders_and_keeps_selection_on_error(self):
        self.client.force_login(self.admin)
        url = reverse('admin:portal_document_add')
        self.assertContains(self.client.get(url), 'ثبت و نمایش به کارفرما')
        response = self.client.post(url, self.upload_data(upload=SimpleUploadedFile('bad.pdf', b'bad')))
        self.assertEqual(response.context['form']['project'].value(), str(self.first.pk))
        self.assertContains(response, self.first.title)
        self.assertNotContains(response, 'name="date"')

    def test_long_employer_identifier_is_rejected_without_server_error(self):
        self.client.force_login(self.admin)
        response = self.client.get('/admin/portal/document/project-options/', {'employer': '9' * 5000})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['projects'], [])
        response = self.client.post(reverse('admin:portal_document_add'), self.upload_data(employer='9' * 5000))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)

    def test_changing_live_category_requires_publish_permission(self):
        from django.contrib.auth.models import Permission
        staff = get_user_model().objects.create_user('category-staff', is_staff=True)
        staff.user_permissions.set(Permission.objects.filter(content_type__app_label='portal', codename='change_document'))
        self.client.force_login(staff)
        response = self.client.post(reverse('admin:portal_document_change', args=[self.document.pk]),
                                    {'category': 'guarantee', '_save': '1'})
        self.assertEqual(response.status_code, 302)
        self.document.refresh_from_db()
        self.assertEqual(self.document.category, 'letter')
        staff.user_permissions.add(Permission.objects.get(content_type__app_label='portal', codename='publish_revision'))
        self.client.post(reverse('admin:portal_document_change', args=[self.document.pk]),
                         {'category': 'incoming', '_save': '1'})
        self.document.refresh_from_db()
        self.assertEqual(self.document.category, 'incoming')

    def test_legacy_contract_migration_preserves_combined_category(self):
        from importlib import import_module
        from django.apps import apps
        from types import SimpleNamespace
        migration = import_module('portal.migrations.0003_alter_revision_options_alter_document_category_and_more')
        document = Document.objects.create(project=self.first, title='تضمین قدیمی', category='contract')
        schema_editor = SimpleNamespace(connection=SimpleNamespace(alias='default'))
        migration.preserve_combined_contracts(apps, schema_editor)
        document.refresh_from_db()
        self.assertEqual(document.category, 'legacy_contract')
        migration.restore_combined_contracts(apps, schema_editor)
        document.refresh_from_db()
        self.assertEqual(document.category, 'contract')
