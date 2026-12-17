import json
import math
from pathlib import Path
import struct

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.spatial.models import Room
from apps.spatial.services import sanitize_shelf_mesh_name


def _build_unit_cube_binary() -> tuple[bytes, int, int, int]:
    """Build binary buffer (positions, normals, uint16 indices) for a 1x1x1 unit cube with base at y=0."""
    faces = [
        # (normal, 4 vertices in CCW order)
        ((0.0, 0.0, 1.0), [(-0.5, 0.0, 0.5), (0.5, 0.0, 0.5), (0.5, 1.0, 0.5), (-0.5, 1.0, 0.5)]),
        ((0.0, 0.0, -1.0), [(0.5, 0.0, -0.5), (-0.5, 0.0, -0.5), (-0.5, 1.0, -0.5), (0.5, 1.0, -0.5)]),
        ((1.0, 0.0, 0.0), [(0.5, 0.0, 0.5), (0.5, 0.0, -0.5), (0.5, 1.0, -0.5), (0.5, 1.0, 0.5)]),
        ((-1.0, 0.0, 0.0), [(-0.5, 0.0, -0.5), (-0.5, 0.0, 0.5), (-0.5, 1.0, 0.5), (-0.5, 1.0, -0.5)]),
        ((0.0, 1.0, 0.0), [(-0.5, 1.0, 0.5), (0.5, 1.0, 0.5), (0.5, 1.0, -0.5), (-0.5, 1.0, -0.5)]),
        ((0.0, -1.0, 0.0), [(-0.5, 0.0, -0.5), (0.5, 0.0, -0.5), (0.5, 0.0, 0.5), (-0.5, 0.0, 0.5)]),
    ]

    pos_bytes = bytearray()
    norm_bytes = bytearray()
    idx_bytes = bytearray()

    for face_idx, (normal, verts) in enumerate(faces):
        base = face_idx * 4
        for vx, vy, vz in verts:
            pos_bytes.extend(struct.pack("<fff", vx, vy, vz))
            norm_bytes.extend(struct.pack("<fff", *normal))
        idx_bytes.extend(struct.pack("<HHHHHH", base, base + 1, base + 2, base, base + 2, base + 3))

    bin_blob = bytes(pos_bytes + norm_bytes + idx_bytes)
    while len(bin_blob) % 4 != 0:
        bin_blob += b"\x00"

    return bin_blob, len(pos_bytes), len(norm_bytes), len(idx_bytes)


def build_room_glb(shelves_data: list[dict]) -> bytes:
    """
    Generate a valid binary glTF 2.0 (.glb) for a Room containing:
    - Floor & subtle back/side walls
    - A named box mesh (`SHELF_<SANITIZED_CODE>`) for each shelf at (x, y, z)
    """
    bin_blob, pos_len, norm_len, idx_len = _build_unit_cube_binary()

    if shelves_data:
        xs = [s["x"] for s in shelves_data]
        zs = [s["z"] for s in shelves_data]
        min_x, max_x = min(xs), max(xs)
        min_z, max_z = min(zs), max(zs)
    else:
        min_x, max_x = -2.0, 2.0
        min_z, max_z = -2.0, 2.0

    center_x = (min_x + max_x) / 2.0
    center_z = (min_z + max_z) / 2.0
    room_w = max(10.0, (max_x - min_x) + 4.0)
    room_d = max(8.0, (max_z - min_z) + 4.0)
    half_w = room_w / 2.0
    half_d = room_d / 2.0

    meshes = [
        {
            "name": "ROOM_FLOOR",
            "primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1}, "indices": 2, "material": 0}],
        },
        {
            "name": "ROOM_WALL",
            "primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1}, "indices": 2, "material": 1}],
        },
    ]

    nodes = [
        {
            "name": "ROOM_FLOOR",
            "mesh": 0,
            "translation": [center_x, -0.1, center_z],
            "scale": [room_w, 0.1, room_d],
        },
        {
            "name": "WALL_BACK",
            "mesh": 1,
            "translation": [center_x, 0.0, center_z - half_d],
            "scale": [room_w, 3.2, 0.15],
        },
        {
            "name": "WALL_LEFT",
            "mesh": 1,
            "translation": [center_x - half_w, 0.0, center_z],
            "scale": [0.15, 3.2, room_d],
        },
        {
            "name": "WALL_RIGHT",
            "mesh": 1,
            "translation": [center_x + half_w, 0.0, center_z],
            "scale": [0.15, 3.2, room_d],
        },
    ]

    for shelf in shelves_data:
        mesh_idx = len(meshes)
        mesh_name = shelf["mesh_name"]
        meshes.append(
            {
                "name": mesh_name,
                "primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1}, "indices": 2, "material": 2}],
            }
        )
        nodes.append(
            {
                "name": mesh_name,
                "mesh": mesh_idx,
                "translation": [shelf["x"], shelf["y"], shelf["z"]],
                "scale": [1.1, 2.1, 0.45],
            }
        )

    gltf = {
        "asset": {
            "version": "2.0",
            "generator": "Bibliotheca Odyssea Starter GLB Generator",
        },
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": [
            {
                "name": "FloorMaterial",
                "pbrMetallicRoughness": {
                    "baseColorFactor": [0.89, 0.91, 0.94, 1.0],
                    "metallicFactor": 0.05,
                    "roughnessFactor": 0.9,
                },
            },
            {
                "name": "WallMaterial",
                "pbrMetallicRoughness": {
                    "baseColorFactor": [0.82, 0.85, 0.90, 1.0],
                    "metallicFactor": 0.0,
                    "roughnessFactor": 0.85,
                },
            },
            {
                "name": "ShelfMaterial",
                "pbrMetallicRoughness": {
                    "baseColorFactor": [0.58, 0.44, 0.31, 1.0],
                    "metallicFactor": 0.1,
                    "roughnessFactor": 0.6,
                },
            },
        ],
        "buffers": [{"byteLength": len(bin_blob)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": pos_len, "target": 34962},
            {"buffer": 0, "byteOffset": pos_len, "byteLength": norm_len, "target": 34962},
            {"buffer": 0, "byteOffset": pos_len + norm_len, "byteLength": idx_len, "target": 34963},
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": 24,
                "type": "VEC3",
                "min": [-0.5, 0.0, -0.5],
                "max": [0.5, 1.0, 0.5],
            },
            {
                "bufferView": 1,
                "componentType": 5126,
                "count": 24,
                "type": "VEC3",
            },
            {
                "bufferView": 2,
                "componentType": 5123,
                "count": 36,
                "type": "SCALAR",
            },
        ],
    }

    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "

    total_length = 12 + 8 + len(json_bytes) + 8 + len(bin_blob)
    header = struct.pack("<4sII", b"glTF", 2, total_length)
    json_chunk = struct.pack("<I4s", len(json_bytes), b"JSON") + json_bytes
    bin_chunk = struct.pack("<I4s", len(bin_blob), b"BIN\x00") + bin_blob
    return header + json_chunk + bin_chunk


class Command(BaseCommand):
    help = "Generează fișiere .glb starter (glTF 2.0) pentru fiecare cameră din baza de date."

    def add_arguments(self, parser):
        parser.add_argument(
            "--room",
            type=str,
            default="",
            help="Slug-ul unei singure camere de regenerat (opțional).",
        )

    def handle(self, *args, **options):
        output_dir = Path(settings.MEDIA_ROOT) / "models_3d"
        output_dir.mkdir(parents=True, exist_ok=True)

        rooms_qs = Room.objects.all().order_by("display_order", "name")
        if options.get("room"):
            rooms_qs = rooms_qs.filter(slug=options["room"])

        rooms = list(rooms_qs)
        if not rooms:
            self.stdout.write(self.style.WARNING("Nu există camere în baza de date."))
            return

        for room in rooms:
            shelves = list(room.get_shelves())
            all_origin = bool(shelves) and all(
                s.position_x == 0 and s.position_y == 0 and s.position_z == 0
                for s in shelves
            )

            if all_origin:
                cols = max(2, min(5, math.ceil(math.sqrt(len(shelves)))))
                rows = math.ceil(len(shelves) / cols)
                spacing_x = 1.8
                spacing_z = 2.2
                for idx, shelf in enumerate(shelves):
                    row = idx // cols
                    col = idx % cols
                    x = round((col - (cols - 1) / 2.0) * spacing_x, 3)
                    z = round((row - (rows - 1) / 2.0) * spacing_z, 3)
                    mesh_name = shelf.mesh_name or sanitize_shelf_mesh_name(shelf.shelf_code)
                    shelf.update_position(x, 0.0, z, mesh_name=mesh_name)
            else:
                for shelf in shelves:
                    if not shelf.mesh_name:
                        shelf.mesh_name = sanitize_shelf_mesh_name(shelf.shelf_code)
                        shelf.save(update_fields=["mesh_name"])

            shelves_data = [
                {
                    "mesh_name": shelf.mesh_name or sanitize_shelf_mesh_name(shelf.shelf_code),
                    "x": float(shelf.position_x),
                    "y": float(shelf.position_y),
                    "z": float(shelf.position_z),
                }
                for shelf in shelves
            ]

            glb_bytes = build_room_glb(shelves_data)
            glb_path = output_dir / f"{room.slug}.glb"
            glb_path.write_bytes(glb_bytes)

            room.model_3d_url = f"{settings.MEDIA_URL}models_3d/{room.slug}.glb"
            room.save(update_fields=["model_3d_url"])

            self.stdout.write(
                self.style.SUCCESS(
                    f"Generat {glb_path.name} ({len(glb_bytes)} bytes, {len(shelves)} rafturi) -> {room.model_3d_url}"
                )
            )
