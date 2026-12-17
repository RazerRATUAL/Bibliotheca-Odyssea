from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import ActivityLog, UserAccount
from apps.catalog.models import Book

from .models import BorrowingRecord


class BorrowingService:
    """Transactional borrowing and return workflow (no due_date)."""

    @staticmethod
    @transaction.atomic
    def borrow(user_id, book_id) -> BorrowingRecord:
        try:
            user = UserAccount.objects.select_for_update().get(pk=user_id)
        except UserAccount.DoesNotExist as exc:
            raise ValidationError("Utilizatorul nu a fost găsit.") from exc

        try:
            book = Book.objects.select_for_update().get(pk=book_id)
        except Book.DoesNotExist as exc:
            raise ValidationError("Cartea nu a fost găsită.") from exc

        if user.account_status != UserAccount.AccountStatus.ACTIVE:
            raise ValidationError("Doar conturile active pot împrumuta cărți.")

        if not book.is_available():
            raise ValidationError("Această carte nu este disponibilă pentru împrumut.")

        if BorrowingRecord.objects.filter(
            user=user, status=BorrowingRecord.BorrowingStatus.ACTIVE
        ).exists():
            raise ValidationError(
                "Ai deja un împrumut activ. Restituie cartea curentă înainte de a împrumuta alta."
            )

        if BorrowingRecord.objects.filter(
            book=book, status=BorrowingRecord.BorrowingStatus.ACTIVE
        ).exists():
            raise ValidationError("Această carte este deja împrumutată de un alt cititor.")

        try:
            record = BorrowingRecord.objects.create(
                user=user,
                book=book,
                status=BorrowingRecord.BorrowingStatus.ACTIVE,
            )
        except IntegrityError as exc:
            raise ValidationError(
                "Împrumutul nu a putut fi înregistrat deoarece există deja un împrumut activ."
            ) from exc

        book.status = Book.BookStatus.BORROWED
        book.save(update_fields=["status", "updated_at"])

        ActivityLog.log(
            user,
            "BOOK_BORROWED",
            f"{user.username} a împrumutat «{book.title}».",
        )
        return record

    @staticmethod
    @transaction.atomic
    def return_book(actor: UserAccount, record_id) -> BorrowingRecord:
        try:
            record = (
                BorrowingRecord.objects.select_for_update()
                .select_related("user", "book")
                .get(pk=record_id)
            )
        except BorrowingRecord.DoesNotExist as exc:
            raise ValidationError("Înregistrarea de împrumut nu a fost găsită.") from exc

        if not actor or (actor.pk != record.user_id and not actor.can_manage_inventory):
            raise PermissionDenied("Nu ai permisiunea să restitui acest împrumut.")

        if record.status != BorrowingRecord.BorrowingStatus.ACTIVE:
            raise ValidationError("Acest împrumut a fost deja restituit.")

        book = Book.objects.select_for_update().get(pk=record.book_id)

        record.status = BorrowingRecord.BorrowingStatus.RETURNED
        record.return_date = timezone.now()
        record.save(update_fields=["status", "return_date"])

        book.status = Book.BookStatus.AVAILABLE
        book.save(update_fields=["status", "updated_at"])
        record.book = book

        ActivityLog.log(
            actor,
            "BOOK_RETURNED",
            f"«{book.title}» a fost restituită (împrumut {record.user.username}).",
        )
        return record

    @staticmethod
    @transaction.atomic
    def reconcile_legacy_loan(actor: UserAccount, book_id) -> Book:
        if not actor or not actor.can_manage_inventory:
            raise PermissionDenied(
                "Doar managerul de bibliotecă sau administratorul poate reconcilia împrumuturile vechi."
            )

        try:
            book = Book.objects.select_for_update().get(pk=book_id)
        except Book.DoesNotExist as exc:
            raise ValidationError("Cartea nu a fost găsită.") from exc

        if book.status != Book.BookStatus.UNAVAILABLE:
            raise ValidationError("Doar cărțile indisponibile pot fi reconciliate la raft.")

        previous_note = book.legacy_loan_note
        book.status = Book.BookStatus.AVAILABLE
        book.legacy_loan_note = ""
        book.save(update_fields=["status", "legacy_loan_note", "updated_at"])

        ActivityLog.log(
            actor,
            "LEGACY_LOAN_RECONCILED",
            f"Împrumut vechi reconciliat pentru «{book.title}» (notă: {previous_note or '—'}).",
        )
        return book
