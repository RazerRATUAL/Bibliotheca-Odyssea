import json
import uuid

from django.core.exceptions import ValidationError
from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods

from apps.accounts.permissions import active_user_required, admin_required, manager_or_admin_required
from apps.catalog.models import Book
from apps.spatial.models import Room, Shelf
from apps.spatial.qr import generate_shelf_qr_svg
from apps.spatial.services import SpatialService, sanitize_shelf_mesh_name


@active_user_required
@require_GET
def explore_3d(request):
    """Render the interactive 3D spatial exploration & admin mapping workspace."""
    rooms = SpatialService.get_rooms_payload()
    selected_room = None
    target_book_payload = None

    book_param = request.GET.get("book", "").strip()
    room_param = request.GET.get("room", "").strip()

    if book_param:
        try:
            book_uuid = uuid.UUID(book_param)
        except ValueError:
            book_uuid = None
        if book_uuid:
            book = (
                Book.objects.select_related("shelf", "shelf__room")
                .filter(pk=book_uuid)
                .first()
            )
            if book and book.shelf and book.shelf.room:
                shelf = book.shelf
                room = shelf.room
                selected_room = {
                    "id": str(room.id),
                    "slug": room.slug,
                }
                target_book_payload = {
                    "id": str(book.id),
                    "title": book.title,
                    "author": book.display_author,
                    "status": book.status,
                    "status_display": book.get_status_display(),
                    "room_id": str(room.id),
                    "room_name": room.name,
                    "room_slug": room.slug,
                    "shelf_id": str(shelf.id),
                    "shelf_code": shelf.shelf_code,
                    "position_x": float(shelf.position_x),
                    "position_y": float(shelf.position_y),
                    "position_z": float(shelf.position_z),
                    "mesh_name": shelf.mesh_name or sanitize_shelf_mesh_name(shelf.shelf_code),
                }

    if not selected_room and room_param:
        matched_room = Room.objects.filter(slug=room_param).first()
        if matched_room:
            selected_room = {
                "id": str(matched_room.id),
                "slug": matched_room.slug,
            }

    if not selected_room and rooms:
        selected_room = {
            "id": rooms[0]["id"],
            "slug": rooms[0]["slug"],
        }

    context = {
        "rooms": rooms,
        "selected_room_id": selected_room["id"] if selected_room else "",
        "selected_room_slug": selected_room["slug"] if selected_room else "",
        "target_book": target_book_payload,
        "is_admin": bool(getattr(request.user, "is_admin", False)),
    }
    return render(request, "spatial/explore_3d.html", context)


@active_user_required
@require_GET
def api_rooms(request):
    return JsonResponse({"rooms": SpatialService.get_rooms_payload()})


@active_user_required
@require_GET
def api_room_layout(request, room_id):
    try:
        payload = SpatialService.get_room_layout(room_id)
    except Room.DoesNotExist:
        return JsonResponse({"error": "Camera nu a fost găsită."}, status=404)
    return JsonResponse(payload)


@active_user_required
@require_GET
def api_shelf_books(request, shelf_id):
    try:
        payload = SpatialService.get_shelf_books(shelf_id)
    except Shelf.DoesNotExist:
        return JsonResponse({"error": "Raftul nu a fost găsit."}, status=404)
    return JsonResponse(payload)


@admin_required
@require_http_methods(["PATCH", "POST"])
def api_shelf_position(request, shelf_id):
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"error": "Payload JSON invalid."}, status=400)

    x = data.get("position_x", data.get("x"))
    y = data.get("position_y", data.get("y"))
    z = data.get("position_z", data.get("z"))
    mesh_name = data.get("mesh_name")

    if x is None or y is None or z is None:
        return JsonResponse({"error": "Coordonatele X, Y și Z sunt obligatorii."}, status=400)

    try:
        updated = SpatialService.update_shelf_position(
            request.user,
            shelf_id,
            x,
            y,
            z,
            mesh_name=mesh_name,
        )
    except Shelf.DoesNotExist:
        return JsonResponse({"error": "Raftul nu a fost găsit."}, status=404)
    except ValidationError as exc:
        return JsonResponse({"error": exc.message}, status=400)

    return JsonResponse({"shelf": updated})


@manager_or_admin_required
@require_GET
def shelf_labels(request):
    """Render printable A4 QR shelf labels with optional room filtering."""
    room_slug = request.GET.get("room", "").strip()
    rooms = Room.objects.order_by("display_order", "name")

    shelves_qs = (
        Shelf.objects.select_related("room")
        .annotate(book_count=Count("books"))
        .order_by("room__display_order", "room__name", "shelf_code")
    )
    if room_slug:
        shelves_qs = shelves_qs.filter(room__slug=room_slug)

    explore_base_url = reverse("spatial:explore_3d")
    items = []
    for shelf in shelves_qs:
        target_url = request.build_absolute_uri(
            f"{explore_base_url}?room={shelf.room.slug}&shelf={shelf.id}"
        )
        items.append(
            {
                "shelf": shelf,
                "target_url": target_url,
                "qr_svg": generate_shelf_qr_svg(target_url),
            }
        )

    return render(
        request,
        "spatial/shelf_labels.html",
        {
            "rooms": rooms,
            "selected_room_slug": room_slug,
            "items": items,
        },
    )
