from pathlib import Path

from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import render
from django.views.decorators.http import require_safe

from regulations.models import DIGITS, Regulation


def regulation_list(request):
    qs = Regulation.objects.filter(is_published=True)
    q = request.GET.get("q", "").strip()[:150]
    kind = request.GET.get("kind", "")
    if kind not in Regulation.Kind.values:
        kind = ""
    if kind:
        qs = qs.filter(kind=kind)
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(summary__icontains=q) | Q(number__icontains=q.translate(DIGITS)))
    page = Paginator(qs, 12).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "regulations/list.html", {"page": page, "q": q, "kind": kind,
                  "kinds": Regulation.Kind.choices, "querystring": params.urlencode()})


@require_safe
def document_file(request, name):
    qs = Regulation.objects.all()
    if not (request.user.is_staff and (request.user.has_perm("regulations.view_regulation") or request.user.has_perm("regulations.change_regulation"))):
        qs = qs.filter(is_published=True)
    document = qs.filter(Q(file=name) | Q(cover=name)).first()
    if not document:
        raise Http404
    is_cover = document.cover.name == name
    field = document.cover if is_cover else document.file
    try:
        handle = field.open("rb")
    except (FileNotFoundError, OSError):
        raise Http404
    content_type = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}.get(Path(name).suffix.lower()) if is_cover else "application/octet-stream"
    response = FileResponse(handle, as_attachment=not is_cover, filename=Path(name).name, content_type=content_type or "application/octet-stream")
    response["Cache-Control"] = "private, no-store"
    return response
