import uuid

from django.core.exceptions import ValidationError
from django.db import models

from apps.spatial.models import Shelf


class Book(models.Model):
    """Physical book copy belonging to a Shelf."""

    class BookStatus(models.TextChoices):
        AVAILABLE = "AVAILABLE", "La raft"
        BORROWED = "BORROWED", "Împrumutată"
        UNAVAILABLE = "UNAVAILABLE", "Indisponibilă"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    shelf = models.ForeignKey(
        Shelf,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="books",
    )
    title = models.CharField(max_length=300, db_index=True)
    author = models.CharField(max_length=255, blank=True, db_index=True)
    isbn = models.CharField(max_length=32, blank=True, db_index=True)
    category = models.CharField(max_length=120, blank=True, db_index=True)
    publication_year = models.IntegerField(null=True, blank=True)
    status = models.CharField(
        max_length=15,
        choices=BookStatus.choices,
        default=BookStatus.AVAILABLE,
        db_index=True,
    )
    volume_details = models.CharField(max_length=100, blank=True)
    physical_note = models.CharField(max_length=150, blank=True)
    legacy_loan_note = models.CharField(max_length=255, blank=True)
    description = models.TextField(blank=True)
    cover_image = models.ImageField(upload_to="covers/", blank=True, null=True)
    cover_image_url = models.URLField(blank=True)
    excel_row_key = models.CharField(max_length=64, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "book"
        ordering = ["shelf__shelf_code", "title"]
        verbose_name = "Carte"
        verbose_name_plural = "Cărți"

    def is_available(self) -> bool:
        return self.status == self.BookStatus.AVAILABLE

    @property
    def active_borrowing(self):
        return self.borrowing_records.filter(status="ACTIVE").select_related("user").first()

    @property
    def display_author(self) -> str:
        return self.author.strip() or "Autor necunoscut"

    def update_details(self, **kwargs):
        allowed = {
            "shelf",
            "title",
            "author",
            "isbn",
            "category",
            "publication_year",
            "status",
            "volume_details",
            "physical_note",
            "legacy_loan_note",
            "description",
            "cover_image_url",
        }
        new_status = kwargs.get("status")
        if new_status and new_status != self.status:
            if self.status == self.BookStatus.BORROWED and new_status == self.BookStatus.UNAVAILABLE:
                raise ValidationError("Cartea împrumutată trebuie restituită înainte de a fi marcată indisponibilă.")
            if self.status == self.BookStatus.UNAVAILABLE and new_status == self.BookStatus.BORROWED:
                raise ValidationError("Cartea indisponibilă trebuie marcată disponibilă înainte de împrumut.")
        for key, value in kwargs.items():
            if key in allowed:
                setattr(self, key, value)
        self.save()
        return self

    def __str__(self) -> str:
        return f"{self.title} — {self.display_author}"
