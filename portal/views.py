from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.views import LoginView
from django.db.models import Max, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from django.views.decorators.clickjacking import xframe_options_sameorigin

from core.jalali import DIGITS, parse_date
from projects.models import Project
from .models import AccessLog, Attachment, Document, EmployerAccount, Revision


class PortalLoginView(LoginView):
    template_name = 'portal/login.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # The shared layout uses the site's settings from the context processor.
        context.pop('site', None)
        return context


def projects_for(user):
    return Project.objects.filter(
        status='ongoing',
        employer_id__in=EmployerAccount.objects.filter(user=user, user__is_active=True).values('client_id'),
    ).select_related('employer')


def revisions_for(user):
    return Revision.objects.filter(published=True, document__project__in=projects_for(user))


@never_cache
@login_required(login_url='portal:login')
@require_safe
def index(request):
    projects = projects_for(request.user).annotate(latest=Max('portal_documents__revisions__published_at', filter=Q(portal_documents__revisions__published=True)))
    return render(request, 'portal/index.html', {'projects': projects})


@never_cache
@login_required(login_url='portal:login')
@require_safe
def project(request, pk):
    item = get_object_or_404(projects_for(request.user), pk=pk)
    revisions = revisions_for(request.user).filter(document__project=item).select_related('document')
    query = request.GET.get('q', '').strip()
    category = request.GET.get('category', '')
    state = request.GET.get('state', '')
    if query:
        revisions = revisions.filter(Q(title__icontains=query) | Q(number__icontains=query.translate(DIGITS)) | Q(sender__icontains=query) | Q(recipient__icontains=query) | Q(reference__icontains=query.translate(DIGITS)) | Q(notes__icontains=query))
    if category:
        revisions = revisions.filter(document__category=category)
    if state:
        revisions = revisions.filter(state__icontains=state)
    error = ''
    for key, lookup in [('from', 'date__gte'), ('to', 'date__lte')]:
        if request.GET.get(key):
            try:
                revisions = revisions.filter(**{lookup: parse_date(request.GET[key])})
            except ValueError:
                error = 'تاریخ شمسی نامعتبر است.'
                revisions = revisions.none()
    return render(request, 'portal/project.html', {'project': item, 'revisions': revisions, 'categories': Document.CATEGORY, 'error': error})


@never_cache
@login_required(login_url='portal:login')
@require_safe
def detail(request, pk):
    revision = get_object_or_404(revisions_for(request.user).select_related('document__project'), pk=pk)
    related = revisions_for(request.user).filter(document_id=revision.document.related_id, document__project_id=revision.document.project_id).first()
    return render(request, 'portal/detail.html', {'revision': revision, 'related': related})


def file_response(request, attachment, download):
    path = settings.DATA_DIR / 'private_project_files' / attachment.key
    try:
        file = path.open('rb')
    except FileNotFoundError:
        raise Http404
    content_types = {'.pdf': 'application/pdf', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp'}
    AccessLog.objects.create(user=request.user, attachment=attachment, action='download' if download else 'preview')
    response = FileResponse(file, as_attachment=download, filename=attachment.filename, content_type=content_types[Path(attachment.key).suffix])
    response['Content-Security-Policy'] = "default-src 'none'; sandbox"
    return response


@never_cache
@login_required(login_url='portal:login')
@require_safe
@xframe_options_sameorigin
def attachment(request, pk):
    item = get_object_or_404(Attachment, pk=pk, revision__in=revisions_for(request.user))
    return file_response(request, item, request.GET.get('download') == '1')


@never_cache
@permission_required('portal.view_revision', raise_exception=True)
@require_safe
def staff_file(request, pk):
    if not request.user.is_staff:
        raise Http404
    return file_response(request, get_object_or_404(Attachment, pk=pk), True)
