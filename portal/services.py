from pathlib import Path

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from projects.models import Project
from .models import Attachment, Document, Revision


UPLOAD_PERMISSIONS = ('portal.add_document', 'portal.add_revision', 'portal.add_attachment', 'portal.publish_revision')


def can_upload(user):
    return user.is_active and user.is_staff and user.has_perms(UPLOAD_PERMISSIONS)


def publish_document(*, user, employer, project, category, notes, upload):
    if not can_upload(user):
        raise PermissionDenied
    attachment = None
    try:
        with transaction.atomic():
            # Recheck ownership and lifecycle under the same transaction as publication.
            project = Project.objects.select_for_update().get(pk=project.pk)
            if project.employer_id != employer.pk or project.status != 'ongoing' or not employer.portal_accounts.filter(user__is_active=True).exists():
                raise ValidationError('پروژه انتخاب‌شده برای این کارفرما در دسترس نیست.')
            if category not in dict(Document.NEW_CATEGORIES):
                raise ValidationError('دسته سند معتبر نیست.')
            title = Path(upload.name).name[:200]
            document = Document.objects.create(project=project, category=category, title=title)
            revision = Revision.objects.create(document=document, version=1, title=title, notes=notes, date=None,
                                               created_by=user, published=True, published_at=timezone.now(), published_by=user)
            attachment = Attachment(revision=revision, title=title)
            attachment.store(upload)
            attachment.save()
        return document
    except Exception:
        if attachment and attachment.key:
            (settings.DATA_DIR / 'private_project_files' / attachment.key).unlink(missing_ok=True)
        raise
