import uuid

from django.db import models
from django.utils import timezone

from apps.accounts.models import UserAccount
from apps.catalog.models import Book


class BorrowingRecord(models.Model):
    """Borrowing transaction linking one ACTIVE UserAccount to one Book (no due_date)."""

    class BorrowingStatus(models.TextChoices):
        ACTIVE = "ACTIVE", "Activ"
        RETURNED = "RETURNED", "Restituit"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        UserAccount,
        on_delete=models.PROTECT,
        related_name="borrowing_records",
    )
    book = models.ForeignKey(
        Book,
        on_delete=models.PROTECT,
        related_name="borrowing_records",
    )
    borrow_date = models.DateTimeField(default=timezone.now)
    return_date = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=15,
        choices=BorrowingStatus.choices,
        default=BorrowingStatus.ACTIVE,
        db_index=True,
    )

    class Meta:
        db_table = "borrowing_record"
        ordering = ["-borrow_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(status="ACTIVE"),
                name="uniq_active_borrowing_per_user",
            ),
            models.UniqueConstraint(
                fields=["book"],
                condition=models.Q(status="ACTIVE"),
                name="uniq_active_borrowing_per_book",
            ),
        ]
        verbose_name = "Înregistrare Împrumut"
        verbose_name_plural = "Înregistrări Împrumuturi"

    @classmethod
    def borrow(cls, user_id, book_id):
        from apps.borrowing.services import BorrowingService

        return BorrowingService.borrow(user_id=user_id, book_id=book_id)

    def return_book(self, actor=None):
        from apps.borrowing.services import BorrowingService

        return BorrowingService.return_book(actor=actor or self.user, record_id=self.pk)

    def __str__(self) -> str:
        return f"{self.user.username} -> {self.book.title} ({self.status})"
