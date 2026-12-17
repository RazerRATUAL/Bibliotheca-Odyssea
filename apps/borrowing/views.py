import json

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.permissions import active_user_required, manager_or_admin_required
from apps.catalog.models import Book

from .models import BorrowingRecord
from .services import BorrowingService


@active_user_required
def tracker_view(request):
    """Borrowing tracker: active loan, history, and manager/admin reconciliation."""
    user_active = (
        BorrowingRecord.objects.filter(
            user=request.user, status=BorrowingRecord.BorrowingStatus.ACTIVE
        )
        .select_related("book", "book__shelf", "book__shelf__room")
        .first()
    )
    user_history = (
        BorrowingRecord.objects.filter(
            user=request.user, status=BorrowingRecord.BorrowingStatus.RETURNED
        )
        .select_related("book", "book__shelf", "book__shelf__room")
        .order_by("-return_date")[:25]
    )

    all_active = []
    legacy_unavailable = []
    if request.user.can_manage_inventory:
        all_active = (
            BorrowingRecord.objects.filter(status=BorrowingRecord.BorrowingStatus.ACTIVE)
            .select_related("user", "book", "book__shelf", "book__shelf__room")
            .order_by("-borrow_date")
        )
        legacy_unavailable = (
            Book.objects.filter(status=Book.BookStatus.UNAVAILABLE)
            .select_related("shelf", "shelf__room")
            .order_by("title")
        )

    return render(
        request,
        "borrowing/tracker.html",
        {
            "user_active": user_active,
            "user_history": user_history,
            "all_active": all_active,
            "legacy_unavailable": legacy_unavailable,
        },
    )


@active_user_required
@require_POST
def borrow_view(request, book_id):
    """Borrow a book via HTML POST and redirect to tracker."""
    try:
        record = BorrowingService.borrow(user_id=request.user.pk, book_id=book_id)
        messages.success(request, f"Ai împrumutat cartea «{record.book.title}».")
    except ValidationError as exc:
        messages.error(request, exc.message if hasattr(exc, "message") else str(exc))
    return redirect(request.POST.get("next") or "borrowing:tracker")


@active_user_required
@require_POST
def return_view(request, record_id):
    """Return a borrowed book via HTML POST and redirect to tracker."""
    try:
        record = BorrowingService.return_book(actor=request.user, record_id=record_id)
        messages.success(request, f"Cartea «{record.book.title}» a fost restituită.")
    except (ValidationError, PermissionDenied) as exc:
        messages.error(request, exc.message if hasattr(exc, "message") else str(exc))
    return redirect(request.POST.get("next") or "borrowing:tracker")


@manager_or_admin_required
@require_POST
def reconcile_view(request, book_id):
    """Reconcile a legacy UNAVAILABLE book back to AVAILABLE."""
    try:
        book = BorrowingService.reconcile_legacy_loan(actor=request.user, book_id=book_id)
        messages.success(request, f"Cartea «{book.title}» a fost reconciliată și este acum la raft.")
    except (ValidationError, PermissionDenied) as exc:
        messages.error(request, exc.message if hasattr(exc, "message") else str(exc))
    return redirect(request.POST.get("next") or "borrowing:tracker")


@active_user_required
@require_POST
def api_borrow_view(request):
    """JSON endpoint: POST {book_id} -> borrow book."""
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Payload JSON invalid."}, status=400)

    book_id = payload.get("book_id")
    if not book_id:
        return JsonResponse({"error": "Câmpul book_id este obligatoriu."}, status=400)

    try:
        record = BorrowingService.borrow(user_id=request.user.pk, book_id=book_id)
    except ValidationError as exc:
        return JsonResponse(
            {"error": exc.message if hasattr(exc, "message") else str(exc)},
            status=400,
        )

    return JsonResponse(
        {
            "status": "ok",
            "record_id": str(record.pk),
            "book_id": str(record.book_id),
            "book_status": record.book.status,
            "borrow_date": record.borrow_date.isoformat(),
        },
        status=201,
    )


@active_user_required
@require_POST
def api_return_view(request):
    """JSON endpoint: POST {record_id} -> return book."""
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Payload JSON invalid."}, status=400)

    record_id = payload.get("record_id")
    if not record_id:
        return JsonResponse({"error": "Câmpul record_id este obligatoriu."}, status=400)

    try:
        record = BorrowingService.return_book(actor=request.user, record_id=record_id)
    except PermissionDenied as exc:
        return JsonResponse({"error": str(exc)}, status=403)
    except ValidationError as exc:
        return JsonResponse(
            {"error": exc.message if hasattr(exc, "message") else str(exc)},
            status=400,
        )

    return JsonResponse(
        {
            "status": "ok",
            "record_id": str(record.pk),
            "book_id": str(record.book_id),
            "book_status": record.book.status,
            "return_date": record.return_date.isoformat() if record.return_date else None,
        },
        status=200,
    )
