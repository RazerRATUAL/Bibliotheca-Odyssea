import csv
import io
import uuid
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.accounts.permissions import manager_or_admin_required
from apps.catalog.models import Book

from .forms import ExcelImportForm
from .services import ExcelExportService, ExcelImportService


def _staging_dir() -> Path:
    path = Path(settings.MEDIA_ROOT) / "tmp_imports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _stage_uploaded_file(request, uploaded_file) -> str:
    token = uuid.uuid4().hex
    ext = Path(uploaded_file.name).suffix.lower() or ".xls"
    target = _staging_dir() / f"{token}{ext}"
    with target.open("wb") as handle:
        for chunk in uploaded_file.chunks():
            handle.write(chunk)
    staged_map = request.session.get("importer_staged_files", {})
    staged_map[token] = str(target)
    request.session["importer_staged_files"] = staged_map
    return token


def _pop_staged_file(request, token: str) -> Path | None:
    if not token:
        return None
    staged_map = request.session.get("importer_staged_files", {})
    path_str = staged_map.get(token)
    if not path_str:
        return None
    path = Path(path_str)
    if path.exists():
        return path
    return None


def _cleanup_staged_file(request, token: str) -> None:
    if not token:
        return
    staged_map = request.session.get("importer_staged_files", {})
    path_str = staged_map.pop(token, None)
    request.session["importer_staged_files"] = staged_map
    if path_str:
        Path(path_str).unlink(missing_ok=True)


@manager_or_admin_required
def sync_console(request):
    """Sync Console view for dry-run preview, confirmed Excel import, and .xlsx export."""
    form = ExcelImportForm()
    result = None
    staged_token = ""
    staged_filename = ""

    if request.method == "POST":
        form = ExcelImportForm(request.POST, request.FILES)
        action = request.POST.get("action", "dry_run")
        staged_token = request.POST.get("staged_token", "").strip()

        if form.is_valid():
            uploaded_file = form.cleaned_data.get("file")
            source = None

            if uploaded_file is not None:
                staged_token = _stage_uploaded_file(request, uploaded_file)
                staged_filename = uploaded_file.name
                source = _pop_staged_file(request, staged_token)
            elif staged_token:
                source = _pop_staged_file(request, staged_token)
                if source is not None:
                    staged_filename = source.name

            if source is None:
                messages.error(request, "Te rugăm să selectezi un fișier .xls sau .xlsx.")
            else:
                dry_run = action != "confirm"
                try:
                    result = ExcelImportService.import_workbook(
                        source,
                        dry_run=dry_run,
                        actor=request.user,
                    )
                    if dry_run:
                        messages.info(
                            request,
                            "Previzualizare (Dry-Run) finalizată. Nicio modificare nu a fost salvată încă.",
                        )
                    else:
                        _cleanup_staged_file(request, staged_token)
                        staged_token = ""
                        messages.success(
                            request,
                            (
                                f"Import finalizat cu succes: {result['books_created']} cărți noi, "
                                f"{result['books_updated']} actualizate, {result['shelves_created']} rafturi noi."
                            ),
                        )
                except Exception as exc:
                    messages.error(request, f"Eroare la procesarea fișierului Excel: {exc}")

    metadata_health = Book.objects.aggregate(
        total=Count("id"),
        categorized=Count("id", filter=~Q(category="")),
        with_year=Count("id", filter=Q(publication_year__isnull=False)),
        with_isbn=Count("id", filter=~Q(isbn="")),
        with_cover=Count(
            "id",
            filter=~Q(cover_image_url="") | (Q(cover_image__isnull=False) & ~Q(cover_image="")),
        ),
        with_description=Count("id", filter=~Q(description="")),
    )

    return render(
        request,
        "importer/sync_console.html",
        {
            "form": form,
            "result": result,
            "staged_token": staged_token,
            "staged_filename": staged_filename,
            "metadata_health": metadata_health,
        },
    )


@manager_or_admin_required
@require_GET
def export_xlsx(request):
    """Export the entire catalog into a 4-sheet .xlsx workbook."""
    payload = ExcelExportService.export_workbook()
    response = HttpResponse(
        payload,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = 'attachment; filename="bibliotheca_odyssea_catalog.xlsx"'
    return response


@manager_or_admin_required
@require_GET
def export_csv(request):
    """Export the entire catalog as a UTF-8-BOM CSV file."""
    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "Camera",
            "Raft",
            "Titlu",
            "Autor",
            "Categorie",
            "ISBN",
            "An",
            "Volum",
            "Status",
            "Nota_Imprumut",
        ]
    )

    books = Book.objects.select_related("shelf", "shelf__room").order_by(
        "shelf__room__display_order",
        "shelf__shelf_code",
        "title",
    )
    for book in books:
        room_name = book.shelf.room.name if book.shelf and book.shelf.room else ""
        shelf_code = book.shelf.shelf_code if book.shelf else ""
        writer.writerow(
            [
                room_name,
                shelf_code,
                book.title,
                book.author,
                book.category,
                book.isbn,
                book.publication_year if book.publication_year is not None else "",
                book.volume_details,
                book.get_status_display(),
                book.legacy_loan_note,
            ]
        )

    response = HttpResponse(buffer.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="bibliotheca_odyssea_catalog.csv"'
    return response
