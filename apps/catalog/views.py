import json

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.permissions import active_user_required, manager_or_admin_required
from apps.borrowing.models import BorrowingRecord
from apps.catalog.assistant import BookAssistantService
from apps.catalog.forms import BookForm
from apps.catalog.models import Book
from apps.catalog.services import CatalogService, MetadataEnrichmentService


@require_GET
def dashboard(request):
    """Catalog dashboard: read-only list for Guests, full search/filter/sort for Active users."""
    context = CatalogService.get_dashboard_context(request.user, request.GET)
    if context["can_manage"]:
        initial = {}
        if context["selected_room"]:
            initial["room"] = context["selected_room"]
        if context["selected_shelf"]:
            initial["shelf_code"] = context["selected_shelf"].shelf_code
        context["add_book_form"] = BookForm(initial=initial)
    return render(request, "catalog/dashboard.html", context)


@active_user_required
@require_GET
def book_detail(request, book_id):
    """Detailed book view with borrowing history, 3D location link, and Manager/Admin controls."""
    book = get_object_or_404(
        Book.objects.select_related("shelf", "shelf__room"),
        pk=book_id,
    )
    can_manage = request.user.can_manage_inventory
    active_loan = (
        BorrowingRecord.objects.filter(
            book=book,
            status=BorrowingRecord.BorrowingStatus.ACTIVE,
        )
        .select_related("user")
        .first()
    )
    borrowing_history = list(
        BorrowingRecord.objects.filter(book=book)
        .select_related("user")
        .order_by("-borrow_date")[:20]
    )
    user_has_active_loan = request.user.has_active_borrowing()

    context = {
        "book": book,
        "active_loan": active_loan,
        "borrowing_history": borrowing_history,
        "can_manage": can_manage,
        "user_has_active_loan": user_has_active_loan,
        "edit_form": BookForm(instance=book) if can_manage else None,
    }
    return render(request, "catalog/book_detail.html", context)


@manager_or_admin_required
@require_POST
def book_create(request):
    """Create a new book from the Stitch Add Book modal."""
    form = BookForm(request.POST, request.FILES)
    if form.is_valid():
        book = CatalogService.create_book_from_form(form, request.user)
        messages.success(request, f"Cartea „{book.title}” a fost adăugată în catalog.")
    else:
        errors = "; ".join(
            f"{field}: {', '.join(errs)}" for field, errs in form.errors.items()
        )
        messages.error(request, f"Nu s-a putut adăuga cartea. {errors}")
    return redirect("catalog:dashboard")


@manager_or_admin_required
@require_POST
def book_edit(request, book_id):
    """Update an existing book's metadata or shelf location."""
    book = get_object_or_404(Book, pk=book_id)
    form = BookForm(request.POST, request.FILES, instance=book)
    if form.is_valid():
        try:
            updated = CatalogService.update_book_from_form(book, form, request.user)
            messages.success(request, f"Cartea „{updated.title}” a fost actualizată.")
        except ValidationError as exc:
            messages.error(request, exc.message)
    else:
        errors = "; ".join(
            f"{field}: {', '.join(errs)}" for field, errs in form.errors.items()
        )
        messages.error(request, f"Eroare la actualizare: {errors}")
    return redirect("catalog:book_detail", book_id=book.id)


@manager_or_admin_required
@require_POST
def book_delete(request, book_id):
    """Delete a book that is not actively borrowed."""
    book = get_object_or_404(Book, pk=book_id)
    title = book.title
    try:
        CatalogService.delete_book(book, request.user)
        messages.success(request, f"Cartea „{title}” a fost ștearsă din catalog.")
        return redirect("catalog:dashboard")
    except ValidationError as exc:
        messages.error(request, exc.message)
        return redirect("catalog:book_detail", book_id=book.id)


@active_user_required
@require_GET
def api_search(request):
    """JSON search endpoint for live catalog lookup and 3D explorer."""
    results = CatalogService.search_books_json(request.GET)
    return JsonResponse({"results": results, "count": len(results)})


@active_user_required
@require_GET
def api_location(request, book_id):
    """Return book, shelf, and room 3D coordinates payload."""
    book = get_object_or_404(
        Book.objects.select_related("shelf", "shelf__room"),
        pk=book_id,
    )
    return JsonResponse(CatalogService.get_book_location_payload(book))


@manager_or_admin_required
@require_POST
def api_enrich(request, book_id):
    """Enrich book metadata from Open Library API."""
    book = get_object_or_404(Book, pk=book_id)
    result = MetadataEnrichmentService.enrich_book(book, actor=request.user)
    status_code = 200 if result.get("success") else 502
    return JsonResponse(result, status=status_code)


@require_POST
def api_assistant_chat(request):
    """Conversational book assistant grounded in the Bibliotheca Odyssea catalog."""
    try:
        payload = json.loads(request.body.decode("utf-8")) if request.body else {}
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"error": "Corp JSON invalid."}, status=400)

    message = payload.get("message")
    if not isinstance(message, str) or not message.strip():
        return JsonResponse({"error": "Te rog introdu o întrebare."}, status=400)
    if len(message.strip()) > 500:
        return JsonResponse({"error": "Întrebarea nu poate depăși 500 de caractere."}, status=400)

    history = payload.get("history")
    if not isinstance(history, list):
        history = []

    result = BookAssistantService.answer(
        user=request.user,
        message=message,
        history=history,
    )
    return JsonResponse(result)
