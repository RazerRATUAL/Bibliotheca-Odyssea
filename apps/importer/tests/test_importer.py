import io
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import openpyxl
from django.core.management import call_command
from django.test import TestCase, override_settings
from PIL import Image

from apps.accounts.models import ActivityLog, UserAccount
from apps.borrowing.models import BorrowingRecord
from apps.catalog.metadata import MetadataEnrichmentService
from apps.catalog.models import Book
from apps.importer.normalizers import (
    build_legacy_loan_note,
    extract_volume_details,
    map_sheet_to_room,
    normalize_shelf_code,
)
from apps.importer.services import ExcelExportService, ExcelImportService
from apps.spatial.models import Room, Shelf

BIBLIOTECA_XLS_PATH = Path("/mnt/shared/utcn/anul 3/SE/Proiect/Database/biblioteca.xls")


class NormalizerTests(TestCase):
    def test_sheet_mapping(self):
        self.assertEqual(map_sheet_to_room("BIBLIOTECA").slug, "biblioteca")
        self.assertEqual(map_sheet_to_room("SUFRAGERIE").slug, "sufragerie")
        self.assertEqual(map_sheet_to_room("prima camera - povest").slug, "prima-camera")
        self.assertEqual(map_sheet_to_room("MATEMATICA SI INFORMATICA").slug, "mate-info")
        self.assertEqual(map_sheet_to_room("Camera Nouă").slug, "camera-noua")

    def test_shelf_normalization(self):
        code, note, warn = normalize_shelf_code(10.0, "SUS", "spate")
        self.assertEqual(code, "10 SUS SPATE")
        self.assertEqual(note, "SPATE")
        self.assertIsNone(warn)

        # Duplicate numeric tokens collapsed ('1 1' -> '1')
        code2, _, warn2 = normalize_shelf_code(1.0, "", 1.0)
        self.assertEqual(code2, "1")
        self.assertIsNone(warn2)

        # Empty A+B -> NEALOCAT + warning
        code3, _, warn3 = normalize_shelf_code("", "", "")
        self.assertEqual(code3, "NEALOCAT")
        self.assertIsNotNone(warn3)

    def test_volume_and_legacy_note(self):
        title, vol = extract_volume_details("ANNA KARENINA      2 vol")
        self.assertEqual(title, "ANNA KARENINA")
        self.assertEqual(vol, "2 vol")

        title2, vol2 = extract_volume_details("TOTUL DESPRE DBASE   vol.1")
        self.assertEqual(title2, "TOTUL DESPRE DBASE")
        self.assertEqual(vol2, "vol.1")

        note = build_legacy_loan_note("tudor  03.08.2013      ", "vol.1")
        self.assertEqual(note, "tudor 03.08.2013 (vol.1)")


class ExcelImporterIntegrationTests(TestCase):
    def test_dry_run_does_not_mutate_db(self):
        self.assertTrue(BIBLIOTECA_XLS_PATH.exists(), f"Missing {BIBLIOTECA_XLS_PATH}")
        summary = ExcelImportService.import_workbook(BIBLIOTECA_XLS_PATH, dry_run=True)

        self.assertTrue(summary["dry_run"])
        self.assertEqual(summary["rooms_count"], 4)
        self.assertGreaterEqual(summary["books_created"], 1900)
        self.assertGreater(summary["legacy_unavailable_count"], 0)
        self.assertGreater(len(summary["warnings"]), 0)

        self.assertEqual(Room.objects.count(), 0)
        self.assertEqual(Shelf.objects.count(), 0)
        self.assertEqual(Book.objects.count(), 0)

    def test_full_import_idempotency_and_export(self):
        admin = UserAccount.objects.create_superuser(
            username="admin_imp",
            email="admin_imp@example.com",
            password="StrongPass123!",
        )
        reader = UserAccount.objects.create_user(
            username="cititor1",
            email="cititor1@example.com",
            password="StrongPass123!",
            account_status=UserAccount.AccountStatus.ACTIVE,
        )

        # 1st import
        summary1 = ExcelImportService.import_workbook(
            BIBLIOTECA_XLS_PATH, dry_run=False, actor=admin
        )
        self.assertEqual(Room.objects.count(), 4)
        self.assertEqual(
            set(Room.objects.values_list("slug", flat=True)),
            {"biblioteca", "sufragerie", "prima-camera", "mate-info"},
        )
        total_books = Book.objects.count()
        self.assertGreaterEqual(total_books, 1900)
        self.assertEqual(summary1["books_created"], total_books)
        self.assertTrue(ActivityLog.objects.filter(action="EXCEL_IMPORTED", user=admin).exists())

        # Check deduplicated shelves (e.g. '1' in SUFRAGERIE, not '1 1')
        sufragerie = Room.objects.get(slug="sufragerie")
        self.assertTrue(Shelf.objects.filter(room=sufragerie, shelf_code="1").exists())
        self.assertFalse(Shelf.objects.filter(room=sufragerie, shelf_code="1 1").exists())
        self.assertTrue(Shelf.objects.filter(room=sufragerie, shelf_code="NEALOCAT").exists())

        # Check Col G/H legacy unavailable book
        medelini = Book.objects.filter(title__icontains="LA MEDELENI").first()
        self.assertIsNotNone(medelini)
        self.assertEqual(medelini.status, Book.BookStatus.UNAVAILABLE)
        self.assertEqual(medelini.legacy_loan_note, "tudor 03.08.2013 (vol.1)")
        self.assertEqual(medelini.volume_details, "2 vol")

        # Mark an available book as actively borrowed in-app
        avail_book = Book.objects.filter(status=Book.BookStatus.AVAILABLE).first()
        self.assertIsNotNone(avail_book)
        BorrowingRecord.objects.create(
            user=reader,
            book=avail_book,
            status=BorrowingRecord.BorrowingStatus.ACTIVE,
        )
        avail_book.status = Book.BookStatus.BORROWED
        avail_book.save(update_fields=["status"])

        # 2nd import: 0 duplicates and active BORROWED status preserved
        summary2 = ExcelImportService.import_workbook(BIBLIOTECA_XLS_PATH, dry_run=False)
        self.assertEqual(summary2["books_created"], 0)
        self.assertEqual(Book.objects.count(), total_books)

        avail_book.refresh_from_db()
        self.assertEqual(avail_book.status, Book.BookStatus.BORROWED)

        # Export to .xlsx and verify with openpyxl
        xlsx_bytes = ExcelExportService.export_workbook()
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), read_only=True)
        try:
            self.assertEqual(
                wb.sheetnames,
                ["BIBLIOTECA", "SUFRAGERIE", "PRIMA CAMERĂ", "MATE & INFO"],
            )
            exported_found_borrowed = False
            exported_found_legacy = False
            for sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                for row in ws.iter_rows(min_row=2, values_only=True):
                    col_g = str(row[6] or "")
                    if col_g.startswith("cititor1 "):
                        exported_found_borrowed = True
                    if col_g == "tudor 03.08.2013 (vol.1)":
                        exported_found_legacy = True
            self.assertTrue(exported_found_borrowed)
            self.assertTrue(exported_found_legacy)
        finally:
            wb.close()

    def test_custom_dynamic_xlsx_and_management_command(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Custom"
        ws.append(["TITLU", "AUTOR", "RAFT", "CAMERA", "CATEGORIE", "ISBN"])
        ws.append(["Clean Code", "Robert C. Martin", "3 SUS", "MATE & INFO", "IT", "9780132350884"])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        buf.name = "custom.xlsx"

        summary = ExcelImportService.import_workbook(buf, dry_run=False)
        self.assertEqual(summary["books_created"], 1)
        book = Book.objects.get(title="Clean Code")
        self.assertEqual(book.category, "IT")
        self.assertEqual(book.isbn, "9780132350884")
        self.assertEqual(book.shelf.room.slug, "mate-info")

        # Management command dry-run smoke test
        out = io.StringIO()
        call_command("import_excel", str(BIBLIOTECA_XLS_PATH), "--dry-run", stdout=out)
        self.assertIn("DRY-RUN", out.getvalue())


class MetadataEnrichmentTests(TestCase):
    def test_enrich_book_populates_missing_fields_and_cover(self):
        room = Room.objects.create(name="BIBLIOTECA", slug="biblioteca")
        shelf = Shelf.objects.create(room=room, shelf_code="1 SUS")
        book = Book.objects.create(shelf=shelf, title="Dune", author="Frank Herbert")

        img_buf = io.BytesIO()
        Image.new("RGB", (20, 30), color=(120, 80, 40)).save(img_buf, format="PNG")
        png_bytes = img_buf.getvalue()

        ol_resp = MagicMock()
        ol_resp.raise_for_status.return_value = None
        ol_resp.json.return_value = {
            "docs": [
                {
                    "isbn": ["9780441172719"],
                    "first_publish_year": 1965,
                    "subject": ["Science Fiction"],
                    "first_sentence": "A beginning is the time for taking the most delicate care.",
                    "cover_i": 12345,
                }
            ]
        }

        cover_resp = MagicMock()
        cover_resp.raise_for_status.return_value = None
        cover_resp.content = png_bytes

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                with patch("apps.catalog.metadata.requests.get", side_effect=[ol_resp, cover_resp]):
                    res = MetadataEnrichmentService.enrich_book(book)

                self.assertTrue(res["updated"])
                book.refresh_from_db()
                self.assertEqual(book.isbn, "9780441172719")
                self.assertEqual(book.publication_year, 1965)
                self.assertEqual(book.category, "Science Fiction")
                self.assertTrue(bool(book.cover_image))

    def test_enrich_book_handles_network_errors_gracefully(self):
        room = Room.objects.create(name="BIBLIOTECA", slug="biblioteca")
        shelf = Shelf.objects.create(room=room, shelf_code="1 SUS")
        book = Book.objects.create(shelf=shelf, title="Unknown Book")

        import requests

        with patch(
            "apps.catalog.metadata.requests.get",
            side_effect=requests.RequestException("Network down"),
        ):
            res = MetadataEnrichmentService.enrich_book(book)

        self.assertFalse(res["updated"])
        self.assertIn("Nu s-au găsit", res["message"])
