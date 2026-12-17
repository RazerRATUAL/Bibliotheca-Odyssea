from decimal import Decimal, InvalidOperation
import re

from django.core.exceptions import ValidationError
from django.db.models import Count, Q

from apps.accounts.models import ActivityLog
from apps.catalog.models import Book
from apps.spatial.models import Room, Shelf


def sanitize_shelf_mesh_name(shelf_code: str) -> str:
    """Return canonical glTF mesh name `SHELF_<SANITIZED_CODE>` for a shelf code."""
    sanitized = re.sub(r"[^A-Za-z0-9_]+", "_", (shelf_code or "").strip().upper()).strip("_")
    return f"SHELF_{sanitized or 'UNNAMED'}"


class SpatialService:
    """Service layer for 3D room layouts, shelf book inspection, and Admin 3D mapping."""

    @staticmethod
    def get_rooms_payload() -> list[dict]:
        rooms = (
            Room.objects.annotate(
                shelf_count=Count("shelves", distinct=True),
                book_count=Count("shelves__books", distinct=True),
            )
            .order_by("display_order", "name")
        )
        return [
            {
                "id": str(room.id),
                "name": room.name,
                "slug": room.slug,
                "subtitle": room.subtitle,
                "model_3d_url": room.model_3d_url,
                "book_count": room.book_count,
                "shelf_count": room.shelf_count,
            }
            for room in rooms
        ]

    @staticmethod
    def get_room_layout(room_id) -> dict:
        room = Room.objects.get(pk=room_id)
        shelves = (
            room.shelves.annotate(
                book_count=Count("books", distinct=True),
                available_count=Count(
                    "books",
                    filter=Q(books__status=Book.BookStatus.AVAILABLE),
                    distinct=True,
                ),
            )
            .order_by("shelf_code")
        )
        return {
            "room": {
                "id": str(room.id),
                "name": room.name,
                "slug": room.slug,
                "subtitle": room.subtitle,
                "model_3d_url": room.model_3d_url,
            },
            "shelves": [
                {
                    "id": str(shelf.id),
                    "shelf_code": shelf.shelf_code,
                    "description": shelf.description,
                    "position_x": float(shelf.position_x),
                    "position_y": float(shelf.position_y),
                    "position_z": float(shelf.position_z),
                    "mesh_name": shelf.mesh_name or sanitize_shelf_mesh_name(shelf.shelf_code),
                    "book_count": shelf.book_count,
                    "available_count": shelf.available_count,
                }
                for shelf in shelves
            ],
        }

    @staticmethod
    def get_shelf_books(shelf_id) -> dict:
        shelf = Shelf.objects.select_related("room").get(pk=shelf_id)
        books = shelf.get_books()
        return {
            "shelf": {
                "id": str(shelf.id),
                "shelf_code": shelf.shelf_code,
                "description": shelf.description,
                "position_x": float(shelf.position_x),
                "position_y": float(shelf.position_y),
                "position_z": float(shelf.position_z),
                "mesh_name": shelf.mesh_name or sanitize_shelf_mesh_name(shelf.shelf_code),
            },
            "room": {
                "id": str(shelf.room.id),
                "name": shelf.room.name,
                "slug": shelf.room.slug,
            },
            "books": [
                {
                    "id": str(book.id),
                    "title": book.title,
                    "author": book.display_author,
                    "status": book.status,
                    "status_display": book.get_status_display(),
                    "volume_details": book.volume_details,
                    "physical_note": book.physical_note,
                }
                for book in books
            ],
        }

    @staticmethod
    def update_shelf_position(admin_user, shelf_id, x, y, z, mesh_name: str | None = None) -> dict:
        try:
            dec_x = Decimal(str(x))
            dec_y = Decimal(str(y))
            dec_z = Decimal(str(z))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValidationError("Coordonatele (X, Y, Z) trebuie să fie valori numerice valide.") from exc

        shelf = Shelf.objects.select_related("room").get(pk=shelf_id)
        shelf.update_position(dec_x, dec_y, dec_z, mesh_name=mesh_name)

        ActivityLog.log(
            admin_user,
            "SHELF_POSITION_UPDATED",
            (
                f"{shelf.room.name} · Raft {shelf.shelf_code} -> "
                f"({shelf.position_x}, {shelf.position_y}, {shelf.position_z}) "
                f"[mesh={shelf.mesh_name or '-'}]"
            ),
        )

        return {
            "id": str(shelf.id),
            "shelf_code": shelf.shelf_code,
            "description": shelf.description,
            "position_x": float(shelf.position_x),
            "position_y": float(shelf.position_y),
            "position_z": float(shelf.position_z),
            "mesh_name": shelf.mesh_name,
        }
