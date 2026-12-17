import io
import re

import requests
from django.core.files.base import ContentFile
from PIL import Image, UnidentifiedImageError

from apps.catalog.models import Book


class MetadataEnrichmentService:
    """Enrich Book metadata and cover images from Open Library with Google Books fallback."""

    OPEN_LIBRARY_SEARCH_URL = "https://openlibrary.org/search.json"
    OPEN_LIBRARY_COVER_URL = "https://covers.openlibrary.org/b/id/{cover_id}-L.jpg"
    GOOGLE_BOOKS_URL = "https://www.googleapis.com/books/v1/volumes"
    TIMEOUT_SECONDS = 3

    @classmethod
    def enrich_book(cls, book: Book) -> dict:
        """Query Open Library (fallback Google Books) and populate missing fields on Book."""
        if not book or not book.title:
            return {"updated": False, "message": "Cartea nu are titlu pentru căutare."}

        metadata = cls._fetch_from_open_library(book)
        source_name = "Open Library"

        if not metadata or cls._needs_more_data(book, metadata):
            gb_metadata = cls._fetch_from_google_books(book)
            if gb_metadata:
                if not metadata:
                    metadata = gb_metadata
                    source_name = "Google Books"
                else:
                    for key, val in gb_metadata.items():
                        if val and not metadata.get(key):
                            metadata[key] = val
                    source_name = "Open Library + Google Books"

        if not metadata:
            return {
                "updated": False,
                "message": "Nu s-au găsit metadate externe pentru această carte.",
            }

        changed_fields: list[str] = []

        if not book.isbn and metadata.get("isbn"):
            book.isbn = str(metadata["isbn"])[:32]
            changed_fields.append("isbn")

        if book.publication_year is None and metadata.get("publication_year"):
            book.publication_year = metadata["publication_year"]
            changed_fields.append("publication_year")

        if not book.description and metadata.get("description"):
            book.description = str(metadata["description"]).strip()
            changed_fields.append("description")

        if not book.category and metadata.get("category"):
            book.category = str(metadata["category"])[:120]
            changed_fields.append("category")

        cover_url = metadata.get("cover_url") or ""
        if cover_url and not book.cover_image_url:
            book.cover_image_url = cover_url[:200]
            changed_fields.append("cover_image_url")

        if cover_url and not book.cover_image:
            saved_cover = cls._download_and_save_cover(book, cover_url)
            if saved_cover:
                changed_fields.append("cover_image")

        if not changed_fields:
            return {
                "updated": False,
                "message": f"Metadatele din {source_name} nu au adus câmpuri noi.",
            }

        # Avoid duplicate save if only cover_image was saved via FileField.save(save=True)
        non_image_fields = [f for f in changed_fields if f != "cover_image"]
        if non_image_fields:
            book.save(update_fields=non_image_fields + ["updated_at"])

        return {
            "updated": True,
            "message": f"Metadate actualizate din {source_name} ({', '.join(changed_fields)}).",
        }

    @staticmethod
    def _needs_more_data(book: Book, metadata: dict) -> bool:
        return (
            (not book.description and not metadata.get("description"))
            or (not book.cover_image and not metadata.get("cover_url"))
        )

    @classmethod
    def _fetch_from_open_library(cls, book: Book) -> dict | None:
        params: dict[str, str | int] = {"limit": 1}
        if book.isbn:
            params["isbn"] = book.isbn.strip()
        else:
            params["title"] = book.title.strip()
            if book.author.strip():
                params["author"] = book.author.strip()

        try:
            resp = requests.get(
                cls.OPEN_LIBRARY_SEARCH_URL,
                params=params,
                timeout=cls.TIMEOUT_SECONDS,
            )
            resp.raise_for_status()
            payload = resp.json()
        except (requests.RequestException, ValueError):
            return None

        docs = payload.get("docs") or []
        if not docs:
            return None

        doc = docs[0]
        isbns = doc.get("isbn") or []
        subjects = doc.get("subject") or []
        cover_id = doc.get("cover_i")
        first_sentence = doc.get("first_sentence")
        if isinstance(first_sentence, list):
            description = " ".join(str(s) for s in first_sentence if s)
        elif isinstance(first_sentence, dict):
            description = str(first_sentence.get("value") or "")
        else:
            description = str(first_sentence or "")

        year = doc.get("first_publish_year")
        try:
            year = int(year) if year is not None else None
        except (TypeError, ValueError):
            year = None

        return {
            "isbn": isbns[0] if isbns else "",
            "publication_year": year,
            "description": description,
            "category": subjects[0] if subjects else "",
            "cover_url": cls.OPEN_LIBRARY_COVER_URL.format(cover_id=cover_id) if cover_id else "",
        }

    @classmethod
    def _fetch_from_google_books(cls, book: Book) -> dict | None:
        if book.isbn:
            query = f"isbn:{book.isbn.strip()}"
        else:
            query = f"intitle:{book.title.strip()}"
            if book.author.strip():
                query += f"+inauthor:{book.author.strip()}"

        try:
            resp = requests.get(
                cls.GOOGLE_BOOKS_URL,
                params={"q": query, "maxResults": 1},
                timeout=cls.TIMEOUT_SECONDS,
            )
            resp.raise_for_status()
            payload = resp.json()
        except (requests.RequestException, ValueError):
            return None

        items = payload.get("items") or []
        if not items:
            return None

        info = items[0].get("volumeInfo") or {}
        isbn = ""
        for identifier in info.get("industryIdentifiers") or []:
            if identifier.get("type") in {"ISBN_13", "ISBN_10"} and identifier.get("identifier"):
                isbn = identifier["identifier"]
                break

        year = None
        published_date = str(info.get("publishedDate") or "")
        year_match = re.match(r"^(\d{4})", published_date)
        if year_match:
            year = int(year_match.group(1))

        categories = info.get("categories") or []
        image_links = info.get("imageLinks") or {}
        cover_url = image_links.get("thumbnail") or image_links.get("smallThumbnail") or ""
        if cover_url.startswith("http://"):
            cover_url = "https://" + cover_url[len("http://"):]

        return {
            "isbn": isbn,
            "publication_year": year,
            "description": str(info.get("description") or ""),
            "category": categories[0] if categories else "",
            "cover_url": cover_url,
        }

    @classmethod
    def _download_and_save_cover(cls, book: Book, cover_url: str) -> bool:
        try:
            resp = requests.get(cover_url, timeout=cls.TIMEOUT_SECONDS)
            resp.raise_for_status()
            content = resp.content
            if not content:
                return False

            # Validate image integrity with Pillow
            img = Image.open(io.BytesIO(content))
            img.verify()

            img = Image.open(io.BytesIO(content))
            fmt = (img.format or "JPEG").upper()
            ext = "png" if fmt == "PNG" else "jpg"
            filename = f"{book.id}.{ext}"
            book.cover_image.save(filename, ContentFile(content), save=True)
            return True
        except (requests.RequestException, UnidentifiedImageError, OSError, ValueError):
            return False
