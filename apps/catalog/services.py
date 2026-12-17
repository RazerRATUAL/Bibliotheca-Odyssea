import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.urls import reverse

from apps.accounts.models import ActivityLog, UserAccount
from apps.borrowing.models import BorrowingRecord
from apps.catalog.models import Book
from apps.spatial.models import Room, Shelf

logger = logging.getLogger(__name__)


class CatalogService:
    """Business logic for catalog browsing, filtering, CRUD, and 3D location lookup."""

    PAGE_SIZE = 24

    SORT_MAP = {
        "raft": ("shelf__room__display_order", "shelf__shelf_code", "title"),
        "title": ("title", "author"),
        "author": ("author", "title"),
        "status": ("status", "shelf__shelf_code", "title"),
    }

    @classmethod
    def is_active_user(cls, user) -> bool:
        return bool(
            user
            and user.is_authenticated
            and user.account_status == UserAccount.AccountStatus.ACTIVE
        )

    @classmethod
    def get_dashboard_context(cls, user, params) -> dict[str, Any]:
        is_active = cls.is_active_user(user)
        can_manage = bool(is_active and user.can_manage_inventory)

        rooms = list(
            Room.objects.annotate(
                book_count=Count("shelves__books", distinct=True),
                borrowed_count=Count(
                    "shelves__books",
                    filter=Q(shelves__books__status=Book.BookStatus.BORROWED),
                    distinct=True,
                ),
            ).order_by("display_order", "name")
        )

        total_books = Book.objects.count()
        borrowed_books = Book.objects.filter(status=Book.BookStatus.BORROWED).count()
        available_books = Book.objects.filter(status=Book.BookStatus.AVAILABLE).count()
        unavailable_books = Book.objects.filter(status=Book.BookStatus.UNAVAILABLE).count()

        active_borrowings_prefetch = Prefetch(
            "borrowing_records",
            queryset=BorrowingRecord.objects.filter(
                status=BorrowingRecord.BorrowingStatus.ACTIVE
            ).select_related("user"),
            to_attr="active_borrowings_list",
        )

        books_qs = Book.objects.select_related("shelf", "shelf__room").prefetch_related(
            active_borrowings_prefetch
        )

        selected_room = None
        selected_shelf = None
        selected_category = ""
        q = ""
        status_filter = "ALL"
        sort_key = "raft"
        view_mode = "grid"

        if is_active:
            room_param = (params.get("room") or "").strip()
            shelf_param = (params.get("shelf") or "").strip()
            selected_category = (params.get("category") or "").strip()
            q = (params.get("q") or "").strip()
            status_filter = (params.get("status") or "ALL").strip().upper()
            sort_key = (params.get("sort") or "raft").strip().lower()
            view_mode = (params.get("view") or "grid").strip().lower()
            if view_mode not in ("grid", "table"):
                view_mode = "grid"
            if sort_key not in cls.SORT_MAP:
                sort_key = "raft"

            if room_param:
                selected_room = (
                    Room.objects.filter(Q(slug=room_param) | Q(id__iexact=room_param)).first()
                    if len(room_param) == 36
                    else Room.objects.filter(slug=room_param).first()
                )
                if selected_room:
                    books_qs = books_qs.filter(shelf__room=selected_room)

            if shelf_param:
                if len(shelf_param) == 36:
                    selected_shelf = Shelf.objects.select_related("room").filter(id=shelf_param).first()
                if not selected_shelf:
                    shelf_qs = Shelf.objects.select_related("room").filter(shelf_code__iexact=shelf_param)
                    if selected_room:
                        shelf_qs = shelf_qs.filter(room=selected_room)
                    selected_shelf = shelf_qs.first()
                if selected_shelf:
                    books_qs = books_qs.filter(shelf=selected_shelf)
                    if not selected_room:
                        selected_room = selected_shelf.room

            if selected_category:
                books_qs = books_qs.filter(category=selected_category)

            if q:
                books_qs = books_qs.filter(
                    Q(title__icontains=q)
                    | Q(author__icontains=q)
                    | Q(isbn__icontains=q)
                    | Q(category__icontains=q)
                    | Q(shelf__shelf_code__icontains=q)
                    | Q(shelf__room__name__icontains=q)
                    | Q(physical_note__icontains=q)
                )

            if status_filter in (
                Book.BookStatus.AVAILABLE,
                Book.BookStatus.BORROWED,
                Book.BookStatus.UNAVAILABLE,
            ):
                books_qs = books_qs.filter(status=status_filter)
            else:
                status_filter = "ALL"

            books_qs = books_qs.order_by(*cls.SORT_MAP[sort_key])
        else:
            books_qs = books_qs.order_by(*cls.SORT_MAP["raft"])

        shelves_qs = Shelf.objects.select_related("room").annotate(
            book_count=Count("books", distinct=True)
        )
        if selected_room:
            shelves_qs = shelves_qs.filter(room=selected_room)
        shelves = list(shelves_qs.order_by("room__display_order", "shelf_code"))

        paginator = Paginator(books_qs, cls.PAGE_SIZE)
        page_number = params.get("page") or 1
        page_obj = paginator.get_page(page_number)

        for book in page_obj.object_list:
            active_list = getattr(book, "active_borrowings_list", [])
            book.current_loan = active_list[0] if active_list else None

        user_active_borrowing = None
        active_borrowings_summary = []
        if is_active:
            user_active_borrowing = (
                BorrowingRecord.objects.filter(
                    user=user,
                    status=BorrowingRecord.BorrowingStatus.ACTIVE,
                )
                .select_related("book", "book__shelf", "book__shelf__room")
                .first()
            )
            if can_manage:
                active_borrowings_summary = list(
                    BorrowingRecord.objects.filter(
                        status=BorrowingRecord.BorrowingStatus.ACTIVE
                    )
                    .select_related("user", "book", "book__shelf", "book__shelf__room")
                    .order_by("-borrow_date")[:6]
                )

        categories = [
            {"name": row["category"], "count": row["count"]}
            for row in Book.objects.exclude(category="")
            .values("category")
            .annotate(count=Count("id"))
            .order_by("-count", "category")
        ]

        return {
            "is_active_user": is_active,
            "is_guest_mode": not is_active,
            "can_manage": can_manage,
            "rooms": rooms,
            "shelves": shelves,
            "categories": categories,
            "selected_room": selected_room,
            "selected_shelf": selected_shelf,
            "selected_category": selected_category,
            "page_obj": page_obj,
            "books": page_obj.object_list,
            "filtered_count": paginator.count,
            "total_books": total_books,
            "borrowed_books": borrowed_books,
            "available_books": available_books,
            "unavailable_books": unavailable_books,
            "q": q,
            "status_filter": status_filter,
            "sort_key": sort_key,
            "view_mode": view_mode,
            "user_active_borrowing": user_active_borrowing,
            "user_active_loan": user_active_borrowing,
            "user_has_active_loan": bool(user_active_borrowing),
            "active_borrowings_summary": active_borrowings_summary,
        }

    @classmethod
    def search_books_json(cls, params) -> list[dict[str, Any]]:
        q = (params.get("q") or "").strip()
        room_slug = (params.get("room") or "").strip()
        category = (params.get("category") or "").strip()
        status_filter = (params.get("status") or "").strip().upper()

        qs = Book.objects.select_related("shelf", "shelf__room")
        if room_slug:
            qs = qs.filter(shelf__room__slug=room_slug)
        if category:
            qs = qs.filter(category=category)
        if status_filter in (
            Book.BookStatus.AVAILABLE,
            Book.BookStatus.BORROWED,
            Book.BookStatus.UNAVAILABLE,
        ):
            qs = qs.filter(status=status_filter)
        if q:
            qs = qs.filter(
                Q(title__icontains=q)
                | Q(author__icontains=q)
                | Q(isbn__icontains=q)
                | Q(category__icontains=q)
                | Q(shelf__shelf_code__icontains=q)
                | Q(shelf__room__name__icontains=q)
            )

        results = []
        for book in qs.order_by("shelf__shelf_code", "title")[:50]:
            results.append(
                {
                    "id": str(book.id),
                    "title": book.title,
                    "author": book.display_author,
                    "isbn": book.isbn,
                    "category": book.category,
                    "status": book.status,
                    "status_display": book.get_status_display(),
                    "shelf_code": book.shelf.shelf_code if book.shelf else "",
                    "room_name": book.shelf.room.name if book.shelf and book.shelf.room else "",
                    "room_slug": book.shelf.room.slug if book.shelf and book.shelf.room else "",
                    "physical_note": book.physical_note,
                    "volume_details": book.volume_details,
                    "detail_url": reverse("catalog:book_detail", args=[book.id]),
                }
            )
        return results

    @classmethod
    def get_book_location_payload(cls, book: Book) -> dict[str, Any]:
        shelf = book.shelf
        room = shelf.room if shelf else None
        return {
            "book": {
                "id": str(book.id),
                "title": book.title,
                "author": book.display_author,
                "status": book.status,
                "status_display": book.get_status_display(),
                "physical_note": book.physical_note,
                "volume_details": book.volume_details,
            },
            "shelf": (
                {
                    "id": str(shelf.id),
                    "shelf_code": shelf.shelf_code,
                    "description": shelf.description,
                    "position_x": float(shelf.position_x),
                    "position_y": float(shelf.position_y),
                    "position_z": float(shelf.position_z),
                    "mesh_name": shelf.mesh_name,
                }
                if shelf
                else None
            ),
            "room": (
                {
                    "id": str(room.id),
                    "name": room.name,
                    "slug": room.slug,
                    "model_3d_url": room.model_3d_url,
                }
                if room
                else None
            ),
        }

    @classmethod
    @transaction.atomic
    def create_book_from_form(cls, form, actor) -> Book:
        book = form.save()
        ActivityLog.log(
            actor,
            "BOOK_CREATED",
            f"Carte adăugată: {book.title} ({book.shelf or 'fără raft'})",
        )
        return book

    @classmethod
    @transaction.atomic
    def update_book_from_form(cls, book: Book, form, actor) -> Book:
        old_status = book.status
        new_status = form.cleaned_data.get("status")
        if new_status and new_status != old_status:
            if old_status == Book.BookStatus.BORROWED and new_status == Book.BookStatus.UNAVAILABLE:
                raise ValidationError(
                    "Cartea împrumutată trebuie restituită înainte de a fi marcată indisponibilă."
                )
            if old_status == Book.BookStatus.UNAVAILABLE and new_status == Book.BookStatus.BORROWED:
                raise ValidationError(
                    "Cartea indisponibilă trebuie marcată disponibilă înainte de împrumut."
                )
        updated = form.save()
        ActivityLog.log(
            actor,
            "BOOK_UPDATED",
            f"Carte actualizată: {updated.title}",
        )
        return updated

    @classmethod
    @transaction.atomic
    def delete_book(cls, book: Book, actor) -> None:
        if book.status == Book.BookStatus.BORROWED or book.borrowing_records.filter(
            status=BorrowingRecord.BorrowingStatus.ACTIVE
        ).exists():
            raise ValidationError("Nu poți șterge o carte care este împrumutată activ.")
        title = book.title
        book.delete()
        ActivityLog.log(actor, "BOOK_DELETED", f"Carte ștearsă: {title}")


class MetadataEnrichmentService:
    """Enrich book metadata (cover, description, year, ISBN, category) via Open Library API."""

    OPEN_LIBRARY_BOOKS_URL = "https://openlibrary.org/api/books"
    OPEN_LIBRARY_SEARCH_URL = "https://openlibrary.org/search.json"
    TIMEOUT_SECONDS = 6

    @classmethod
    def _fetch_json(cls, url: str) -> dict[str, Any]:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "BibliothecaOdyssea/1.0 (Django Catalog)"},
        )
        with urllib.request.urlopen(req, timeout=cls.TIMEOUT_SECONDS) as resp:
            return json.loads(resp.read().decode("utf-8"))

    @classmethod
    def enrich_book(cls, book: Book, actor=None) -> dict[str, Any]:
        updated_fields: list[str] = []
        clean_isbn = "".join(ch for ch in (book.isbn or "") if ch.isalnum())

        try:
            if clean_isbn:
                query = urllib.parse.urlencode(
                    {
                        "bibkeys": f"ISBN:{clean_isbn}",
                        "format": "json",
                        "jscmd": "data",
                    }
                )
                payload = cls._fetch_json(f"{cls.OPEN_LIBRARY_BOOKS_URL}?{query}")
                entry = payload.get(f"ISBN:{clean_isbn}")
                if entry:
                    updated_fields = cls._apply_openlibrary_data(book, entry)

            if not updated_fields:
                params = {"title": book.title, "limit": 1}
                if book.author:
                    params["author"] = book.author
                query = urllib.parse.urlencode(params)
                payload = cls._fetch_json(f"{cls.OPEN_LIBRARY_SEARCH_URL}?{query}")
                docs = payload.get("docs") or []
                if docs:
                    updated_fields = cls._apply_openlibrary_search_doc(book, docs[0])
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            logger.warning("Open Library enrichment failed for %s: %s", book.id, exc)
            return {
                "success": False,
                "error": "Serviciul extern Open Library nu a răspuns la timp.",
            }

        if updated_fields:
            book.save(update_fields=updated_fields + ["updated_at"])
            if actor:
                ActivityLog.log(
                    actor,
                    "BOOK_METADATA_ENRICHED",
                    f"Metadate îmbogățite pentru '{book.title}': {', '.join(updated_fields)}",
                )
            return {
                "success": True,
                "updated_fields": updated_fields,
                "message": f"Actualizat: {', '.join(updated_fields)}.",
                "cover_image_url": book.cover_image_url,
                "publication_year": book.publication_year,
                "isbn": book.isbn,
                "category": book.category,
                "description": book.description,
            }

        return {
            "success": True,
            "updated_fields": [],
            "message": "Nu au fost găsite câmpuri noi de completat în Open Library.",
        }

    @classmethod
    def _apply_openlibrary_data(cls, book: Book, entry: dict[str, Any]) -> list[str]:
        updated: list[str] = []
        if not book.author and entry.get("authors"):
            names = [a.get("name", "") for a in entry["authors"] if a.get("name")]
            if names:
                book.author = ", ".join(names)[:255]
                updated.append("author")

        if not book.cover_image_url and isinstance(entry.get("cover"), dict):
            cover = entry["cover"].get("large") or entry["cover"].get("medium")
            if cover:
                book.cover_image_url = cover
                updated.append("cover_image_url")

        if not book.publication_year and entry.get("publish_date"):
            year = cls._extract_year(str(entry["publish_date"]))
            if year:
                book.publication_year = year
                updated.append("publication_year")

        if not book.category and entry.get("subjects"):
            subj = entry["subjects"][0]
            name = subj.get("name") if isinstance(subj, dict) else str(subj)
            if name:
                book.category = name[:120]
                updated.append("category")

        if not book.description:
            notes = entry.get("notes") or entry.get("excerpts", [{}])[0].get("text", "")
            if isinstance(notes, dict):
                notes = notes.get("value", "")
            if notes:
                book.description = str(notes)[:2000]
                updated.append("description")

        return updated

    @classmethod
    def _apply_openlibrary_search_doc(cls, book: Book, doc: dict[str, Any]) -> list[str]:
        updated: list[str] = []
        if not book.author and doc.get("author_name"):
            book.author = ", ".join(doc["author_name"][:3])[:255]
            updated.append("author")

        if not book.isbn and doc.get("isbn"):
            book.isbn = str(doc["isbn"][0])[:32]
            updated.append("isbn")

        if not book.publication_year and doc.get("first_publish_year"):
            try:
                book.publication_year = int(doc["first_publish_year"])
                updated.append("publication_year")
            except (TypeError, ValueError):
                pass

        if not book.cover_image_url and doc.get("cover_i"):
            book.cover_image_url = f"https://covers.openlibrary.org/b/id/{doc['cover_i']}-L.jpg"
            updated.append("cover_image_url")

        if not book.category and doc.get("subject"):
            book.category = str(doc["subject"][0])[:120]
            updated.append("category")

        return updated

    @staticmethod
    def _extract_year(text: str) -> int | None:
        for token in text.replace(",", " ").split():
            if token.isdigit() and len(token) == 4:
                year = int(token)
                if 1000 <= year <= 2100:
                    return year
        return None
