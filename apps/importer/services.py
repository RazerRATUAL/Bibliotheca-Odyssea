import io
import re
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import openpyxl
import xlrd
from django.db import transaction

from apps.accounts.models import ActivityLog
from apps.borrowing.models import BorrowingRecord
from apps.catalog.models import Book
from apps.spatial.models import Room, Shelf

from .normalizers import (
    build_legacy_loan_note,
    clean_cell,
    compute_excel_row_key,
    extract_volume_details,
    map_sheet_to_room,
    normalize_shelf_code,
)

OLE2_MAGIC = b"\xd0\xcf\x11\xe0"
ZIP_MAGIC = b"PK\x03\x04"

_HEADER_ALIASES = {
    "TITLU": "title",
    "TITLE": "title",
    "AUTOR": "author",
    "AUTHOR": "author",
    "RAFT": "shelf",
    "SHELF": "shelf",
    "SHELF_CODE": "shelf",
    "NIVEL": "level",
    "LEVEL": "level",
    "POZITIE": "position",
    "POSITION": "position",
    "PHYSICAL_NOTE": "position",
    "CAMERA": "room",
    "ROOM": "room",
    "CATEGORIE": "category",
    "CATEGORY": "category",
    "ISBN": "isbn",
    "LOCUL": "loan_note",
    "IMPRUMUT": "loan_note",
    "LEGACY_LOAN_NOTE": "loan_note",
    "NOTE": "loan_note",
    "VOLUM": "volume",
    "VOLUME": "volume",
    "VOLUME_DETAILS": "volume",
}


def _read_workbook_bytes(file_obj_or_path) -> tuple[bytes, str]:
    if isinstance(file_obj_or_path, (str, Path)):
        path = Path(file_obj_or_path)
        return path.read_bytes(), path.name
    if hasattr(file_obj_or_path, "seek"):
        file_obj_or_path.seek(0)
    data = file_obj_or_path.read()
    name = getattr(file_obj_or_path, "name", "") or ""
    return data, name


def _iter_sheets_from_bytes(data: bytes, filename: str = "") -> list[tuple[str, list[list]]]:
    """Load sheets from .xls (xlrd) or .xlsx (openpyxl) into a uniform list of (sheet_name, rows)."""
    lower_name = filename.lower()
    is_ole2 = data[:4] == OLE2_MAGIC
    is_zip = data[:4] == ZIP_MAGIC

    if is_ole2 or (lower_name.endswith(".xls") and not is_zip):
        wb = xlrd.open_workbook(file_contents=data)
        sheets = []
        for sheet_name in wb.sheet_names():
            sh = wb.sheet_by_name(sheet_name)
            rows = [
                [sh.cell_value(r, c) for c in range(sh.ncols)]
                for r in range(sh.nrows)
            ]
            sheets.append((sheet_name, rows))
        return sheets

    if is_zip or lower_name.endswith(".xlsx"):
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        try:
            sheets = []
            for sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                rows = [list(row) for row in ws.iter_rows(values_only=True)]
                sheets.append((sheet_name, rows))
            return sheets
        finally:
            wb.close()

    raise ValueError("Format de fișier nesuportat. Încărcați un fișier .xls sau .xlsx.")


def _detect_dynamic_header(rows: list[list]) -> tuple[int | None, dict[str, int]]:
    """Detect if a sheet uses custom named headers (e.g. TITLU, AUTOR, RAFT, CAMERA, CATEGORIE, ISBN)."""
    for idx, row in enumerate(rows[:3]):
        cells = [clean_cell(c).upper() for c in row]
        if len(cells) >= 6 and cells[4] == "AUTOR" and cells[5] == "TITLU":
            return None, {}
        mapped: dict[str, int] = {}
        for col_idx, val in enumerate(cells):
            if val in _HEADER_ALIASES and _HEADER_ALIASES[val] not in mapped:
                mapped[_HEADER_ALIASES[val]] = col_idx
        if "title" in mapped and len(mapped) >= 2:
            return idx, mapped
    return None, {}


def _default_shelf_coords(idx: int, shelf_code: str) -> tuple[Decimal, Decimal, Decimal, str]:
    col = idx % 5
    row = idx // 5
    pos_x = Decimal(f"{col * 2.2:.3f}")
    pos_y = Decimal("1.200") if "SUS" in shelf_code else Decimal("0.300")
    pos_z = Decimal(f"{row * 2.5:.3f}")
    mesh_suffix = re.sub(r"[^A-Z0-9]+", "_", shelf_code).strip("_") or "NEALOCAT"
    return pos_x, pos_y, pos_z, f"SHELF_{mesh_suffix}"


class ExcelImportService:
    """Idempotent Excel (.xls / .xlsx) importer for Bibliotheca Odyssea."""

    @classmethod
    def import_workbook(cls, file_obj_or_path, *, dry_run: bool = False, actor=None) -> dict:
        data, filename = _read_workbook_bytes(file_obj_or_path)
        sheets = _iter_sheets_from_bytes(data, filename)

        if dry_run:
            with transaction.atomic():
                sid = transaction.savepoint()
                try:
                    summary = cls._process_sheets(sheets, dry_run=True, actor=None)
                finally:
                    transaction.savepoint_rollback(sid)
                return summary

        with transaction.atomic():
            return cls._process_sheets(sheets, dry_run=False, actor=actor)

    @classmethod
    def _process_sheets(
        cls,
        sheets: list[tuple[str, list[list]]],
        *,
        dry_run: bool,
        actor=None,
    ) -> dict:
        warnings: list[str] = []
        skipped_rows: list[str] = []
        sample_rows: list[dict] = []
        rooms_seen: set[str] = set()
        shelves_created = 0
        books_created = 0
        books_updated = 0
        books_skipped = 0
        legacy_unavailable_count = 0

        occurrence_counter: dict[tuple[str, str, str, str], int] = defaultdict(int)
        shelf_cache: dict[tuple[str, str], Shelf] = {}
        room_cache: dict[str, Room] = {}
        room_shelf_counts: dict[str, int] = {}

        def get_or_create_room(sheet_label: str, order_hint: int) -> Room:
            spec = map_sheet_to_room(sheet_label, fallback_order=order_hint)
            if spec.slug in room_cache:
                return room_cache[spec.slug]
            room, created = Room.objects.get_or_create(
                slug=spec.slug,
                defaults={
                    "name": spec.name,
                    "excel_sheet_name": sheet_label,
                    "subtitle": spec.subtitle,
                    "icon_name": spec.icon_name,
                    "display_order": spec.display_order,
                },
            )
            if not created and not room.excel_sheet_name:
                room.excel_sheet_name = sheet_label
                room.save(update_fields=["excel_sheet_name"])
            room_cache[spec.slug] = room
            room_shelf_counts[spec.slug] = room.shelves.count()
            return room

        def get_or_create_shelf(room: Room, shelf_code: str) -> Shelf:
            nonlocal shelves_created
            cache_key = (room.slug, shelf_code)
            if cache_key in shelf_cache:
                return shelf_cache[cache_key]
            shelf = Shelf.objects.filter(room=room, shelf_code=shelf_code).first()
            if shelf is None:
                idx = room_shelf_counts.get(room.slug, 0)
                pos_x, pos_y, pos_z, mesh_name = _default_shelf_coords(idx, shelf_code)
                shelf = Shelf.objects.create(
                    room=room,
                    shelf_code=shelf_code,
                    position_x=pos_x,
                    position_y=pos_y,
                    position_z=pos_z,
                    mesh_name=mesh_name,
                )
                room_shelf_counts[room.slug] = idx + 1
                shelves_created += 1
            shelf_cache[cache_key] = shelf
            return shelf

        for sheet_idx, (sheet_name, rows) in enumerate(sheets, start=1):
            header_row_idx, col_map = _detect_dynamic_header(rows)
            default_room = get_or_create_room(sheet_name, order_hint=100 + sheet_idx)
            rooms_seen.add(default_room.slug)

            for row_idx, row in enumerate(rows):
                if header_row_idx is not None and row_idx == header_row_idx:
                    continue

                def cell_at(index: int):
                    return row[index] if index < len(row) else ""

                if col_map:
                    raw_title = clean_cell(cell_at(col_map["title"])) if "title" in col_map else ""
                    author = clean_cell(cell_at(col_map["author"])) if "author" in col_map else ""
                    col_a = cell_at(col_map["shelf"]) if "shelf" in col_map else ""
                    col_b = cell_at(col_map["level"]) if "level" in col_map else ""
                    col_c = cell_at(col_map["position"]) if "position" in col_map else ""
                    room_override = clean_cell(cell_at(col_map["room"])) if "room" in col_map else ""
                    category = clean_cell(cell_at(col_map["category"])) if "category" in col_map else ""
                    isbn = clean_cell(cell_at(col_map["isbn"])) if "isbn" in col_map else ""
                    col_g = cell_at(col_map["loan_note"]) if "loan_note" in col_map else ""
                    col_h = cell_at(col_map["volume"]) if "volume" in col_map else ""
                    row_room = (
                        get_or_create_room(room_override, order_hint=150 + sheet_idx)
                        if room_override
                        else default_room
                    )
                    rooms_seen.add(row_room.slug)
                else:
                    col_a = cell_at(0)
                    col_b = cell_at(1)
                    col_c = cell_at(2)
                    author = clean_cell(cell_at(4))
                    raw_title = clean_cell(cell_at(5))
                    col_g = cell_at(6)
                    col_h = cell_at(7)
                    category = ""
                    isbn = ""
                    row_room = default_room

                    if author.upper() == "AUTOR" and raw_title.upper() == "TITLU":
                        continue

                if not raw_title:
                    books_skipped += 1
                    skipped_rows.append(f"{sheet_name}:{row_idx + 1}")
                    continue

                title, extracted_vol = extract_volume_details(raw_title)
                if col_map and "volume" in col_map:
                    explicit_vol = clean_cell(col_h)
                    volume_details = explicit_vol or extracted_vol
                    legacy_loan_note = clean_cell(col_g)
                else:
                    volume_details = extracted_vol
                    legacy_loan_note = build_legacy_loan_note(col_g, col_h)

                shelf_code, physical_note, shelf_warning = normalize_shelf_code(col_a, col_b, col_c)
                if shelf_warning:
                    warnings.append(f"{sheet_name} rând {row_idx + 1}: {shelf_warning}")

                shelf = get_or_create_shelf(row_room, shelf_code)

                occ_key = (
                    row_room.slug,
                    shelf_code,
                    author.lower(),
                    title.lower(),
                )
                occurrence_idx = occurrence_counter[occ_key]
                occurrence_counter[occ_key] = occurrence_idx + 1

                row_key = compute_excel_row_key(
                    room_slug=row_room.slug,
                    shelf_code=shelf_code,
                    author=author,
                    title=title,
                    occurrence_idx=occurrence_idx,
                )

                existing_book = Book.objects.filter(excel_row_key=row_key).first()
                if existing_book is not None:
                    is_borrowed = (
                        existing_book.status == Book.BookStatus.BORROWED
                        or existing_book.borrowing_records.filter(status="ACTIVE").exists()
                    )
                    if is_borrowed:
                        target_status = Book.BookStatus.BORROWED
                    elif legacy_loan_note:
                        target_status = Book.BookStatus.UNAVAILABLE
                    else:
                        target_status = Book.BookStatus.AVAILABLE

                    existing_book.shelf = shelf
                    existing_book.title = title[:300]
                    existing_book.author = author[:255]
                    existing_book.volume_details = volume_details[:100]
                    existing_book.physical_note = physical_note[:150]
                    existing_book.legacy_loan_note = legacy_loan_note[:255]
                    if category:
                        existing_book.category = category[:120]
                    if isbn:
                        existing_book.isbn = isbn[:32]
                    existing_book.status = target_status
                    existing_book.save()
                    books_updated += 1
                else:
                    target_status = (
                        Book.BookStatus.UNAVAILABLE
                        if legacy_loan_note
                        else Book.BookStatus.AVAILABLE
                    )
                    Book.objects.create(
                        shelf=shelf,
                        title=title[:300],
                        author=author[:255],
                        isbn=isbn[:32],
                        category=category[:120],
                        status=target_status,
                        volume_details=volume_details[:100],
                        physical_note=physical_note[:150],
                        legacy_loan_note=legacy_loan_note[:255],
                        excel_row_key=row_key,
                    )
                    books_created += 1

                if target_status == Book.BookStatus.UNAVAILABLE and legacy_loan_note:
                    legacy_unavailable_count += 1

                if len(sample_rows) < 15:
                    sample_rows.append(
                        {
                            "room": row_room.name,
                            "shelf_code": shelf_code,
                            "author": author,
                            "title": title,
                            "volume_details": volume_details,
                            "status": target_status,
                            "legacy_loan_note": legacy_loan_note,
                        }
                    )

        if not dry_run and actor is not None:
            ActivityLog.log(
                actor,
                "EXCEL_IMPORTED",
                (
                    f"Camere: {len(rooms_seen)}, Rafturi noi: {shelves_created}, "
                    f"Cărți create: {books_created}, Actualizate: {books_updated}, "
                    f"Sărite: {books_skipped}"
                ),
            )

        return {
            "dry_run": dry_run,
            "rooms_count": len(rooms_seen),
            "shelves_created": shelves_created,
            "books_created": books_created,
            "books_updated": books_updated,
            "books_skipped": books_skipped,
            "legacy_unavailable_count": legacy_unavailable_count,
            "warnings": warnings,
            "sample_rows": sample_rows,
            "skipped_rows": skipped_rows,
        }


def _split_shelf_for_export(shelf_code: str, physical_note: str) -> tuple[str, str, str]:
    tokens = (shelf_code or "").split()
    col_a = ""
    col_b = ""
    col_c = physical_note or ""
    if not tokens:
        return "", "", col_c
    if tokens[0].isdigit():
        col_a = tokens[0]
        rest = tokens[1:]
    else:
        rest = tokens
    b_parts = []
    c_parts = []
    for tok in rest:
        if tok in {"FATA", "SPATE"} and not col_c:
            c_parts.append(tok.lower())
        else:
            b_parts.append(tok)
    col_b = " ".join(b_parts)
    if not col_c and c_parts:
        col_c = " ".join(c_parts)
    return col_a, col_b, col_c


class ExcelExportService:
    """Export all Rooms, Shelves, and Books into a 4-sheet .xlsx workbook."""

    DEFAULT_SHEET_NAMES = ["BIBLIOTECA", "SUFRAGERIE", "PRIMA CAMERĂ", "MATE & INFO"]

    @classmethod
    def export_workbook(cls) -> bytes:
        wb = openpyxl.Workbook()
        # Remove default empty sheet after creating room sheets
        default_ws = wb.active

        active_borrowings = {
            br.book_id: br
            for br in BorrowingRecord.objects.filter(
                status=BorrowingRecord.BorrowingStatus.ACTIVE
            ).select_related("user")
        }

        rooms = list(Room.objects.all().order_by("display_order", "name"))
        if not rooms:
            for name in cls.DEFAULT_SHEET_NAMES:
                ws = wb.create_sheet(title=name[:31])
                ws.append(["RAFT", "NIVEL", "POZITIE", "", "AUTOR", "TITLU", "LOCUL", "VOLUM"])
        else:
            for room in rooms:
                ws = wb.create_sheet(title=room.name[:31])
                ws.append(["RAFT", "NIVEL", "POZITIE", "", "AUTOR", "TITLU", "LOCUL", "VOLUM"])
                books = (
                    Book.objects.filter(shelf__room=room)
                    .select_related("shelf")
                    .order_by("shelf__shelf_code", "title")
                )
                for book in books:
                    col_a, col_b, col_c = _split_shelf_for_export(
                        book.shelf.shelf_code if book.shelf else "",
                        book.physical_note,
                    )
                    active_br = active_borrowings.get(book.id)
                    if book.status == Book.BookStatus.BORROWED and active_br is not None:
                        col_g = f"{active_br.user.username} {active_br.borrow_date:%d.%m.%Y}"
                    else:
                        col_g = book.legacy_loan_note
                    ws.append(
                        [
                            col_a,
                            col_b,
                            col_c,
                            "",
                            book.author,
                            book.title,
                            col_g,
                            book.volume_details,
                        ]
                    )

        if len(wb.sheetnames) > 1:
            wb.remove(default_ws)

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
