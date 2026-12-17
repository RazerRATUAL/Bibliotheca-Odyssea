import json
from pathlib import Path
import struct
import tempfile

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import include, path, reverse

from apps.accounts.models import ActivityLog, UserAccount
from apps.catalog.models import Book
from apps.spatial.models import Room, Shelf

urlpatterns = [
    path("accounts/", include("apps.accounts.urls")),
    path("borrowing/", include("apps.borrowing.urls")),
    path("explore-3d/", include("apps.spatial.urls")),
    path("excel-sync/", include("apps.importer.urls")),
    path("", include("apps.catalog.urls")),
]


@override_settings(ROOT_URLCONF="apps.spatial.tests.test_spatial")
class SpatialModuleTests(TestCase):
    def setUp(self):
        self.admin = UserAccount.objects.create_user(
            username="spatial_admin",
            email="spatial_admin@example.com",
            password="Password123!",
            role=UserAccount.Role.ADMINISTRATOR,
            account_status=UserAccount.AccountStatus.ACTIVE,
            is_active=True,
        )
        self.member = UserAccount.objects.create_user(
            username="spatial_member",
            email="spatial_member@example.com",
            password="Password123!",
            role=UserAccount.Role.REGISTERED_USER,
            account_status=UserAccount.AccountStatus.ACTIVE,
            is_active=True,
        )
        self.room = Room.objects.create(
            name="Biblioteca",
            slug="biblioteca",
            subtitle="Camera principală",
            display_order=1,
        )
        self.shelf_a = Shelf.objects.create(room=self.room, shelf_code="A1", description="Raft A1")
        self.shelf_b = Shelf.objects.create(room=self.room, shelf_code="A2", description="Raft A2")
        self.book = Book.objects.create(
            shelf=self.shelf_a,
            title="Odiseea",
            author="Homer",
            status=Book.BookStatus.AVAILABLE,
            volume_details="Vol. I",
            physical_note="Ediție cartonată",
        )

    def test_generate_starter_glb_outputs_valid_glb_and_auto_arranges(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media, MEDIA_URL="/media/"):
                call_command("generate_starter_glb")

                glb_path = Path(tmp_media) / "models_3d" / "biblioteca.glb"
                self.assertTrue(glb_path.exists())
                raw = glb_path.read_bytes()
                self.assertTrue(raw.startswith(b"glTF"))
                magic, version, total_length = struct.unpack("<4sII", raw[:12])
                self.assertEqual(magic, b"glTF")
                self.assertEqual(version, 2)
                self.assertEqual(total_length, len(raw))

                self.room.refresh_from_db()
                self.assertEqual(self.room.model_3d_url, "/media/models_3d/biblioteca.glb")

                self.shelf_a.refresh_from_db()
                self.shelf_b.refresh_from_db()
                self.assertEqual(self.shelf_a.mesh_name, "SHELF_A1")
                self.assertEqual(self.shelf_b.mesh_name, "SHELF_A2")
                self.assertNotEqual(
                    (self.shelf_a.position_x, self.shelf_a.position_z),
                    (self.shelf_b.position_x, self.shelf_b.position_z),
                )

    def test_api_rooms_returns_counts(self):
        self.client.force_login(self.member)
        resp = self.client.get(reverse("spatial:api_rooms"))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(len(data["rooms"]), 1)
        room_data = data["rooms"][0]
        self.assertEqual(room_data["slug"], "biblioteca")
        self.assertEqual(room_data["shelf_count"], 2)
        self.assertEqual(room_data["book_count"], 1)

    def test_api_room_layout_returns_shelves(self):
        self.client.force_login(self.member)
        resp = self.client.get(reverse("spatial:api_room_layout", args=[self.room.id]))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["room"]["id"], str(self.room.id))
        self.assertEqual(len(data["shelves"]), 2)
        shelf_codes = {s["shelf_code"] for s in data["shelves"]}
        self.assertEqual(shelf_codes, {"A1", "A2"})

    def test_api_shelf_books_returns_books(self):
        self.client.force_login(self.member)
        resp = self.client.get(reverse("spatial:api_shelf_books", args=[self.shelf_a.id]))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["shelf"]["shelf_code"], "A1")
        self.assertEqual(data["room"]["slug"], "biblioteca")
        self.assertEqual(len(data["books"]), 1)
        self.assertEqual(data["books"][0]["title"], "Odiseea")
        self.assertEqual(data["books"][0]["status"], "AVAILABLE")

    def test_api_shelf_position_admin_allowed_and_member_forbidden(self):
        url = reverse("spatial:api_shelf_position", args=[self.shelf_a.id])
        payload = json.dumps({"x": 2.5, "y": 0.0, "z": -1.75, "mesh_name": "SHELF_A1_CUSTOM"})

        self.client.force_login(self.member)
        forbidden_resp = self.client.patch(url, data=payload, content_type="application/json")
        self.assertEqual(forbidden_resp.status_code, 403)

        self.client.force_login(self.admin)
        ok_resp = self.client.patch(url, data=payload, content_type="application/json")
        self.assertEqual(ok_resp.status_code, 200)
        self.shelf_a.refresh_from_db()
        self.assertEqual(float(self.shelf_a.position_x), 2.5)
        self.assertEqual(float(self.shelf_a.position_z), -1.75)
        self.assertEqual(self.shelf_a.mesh_name, "SHELF_A1_CUSTOM")
        self.assertTrue(
            ActivityLog.objects.filter(user=self.admin, action="SHELF_POSITION_UPDATED").exists()
        )

    def test_shelf_labels_rbac_and_svg_output(self):
        manager = UserAccount.objects.create_user(
            username="spatial_manager",
            email="spatial_manager@example.com",
            password="Password123!",
            role=UserAccount.Role.LIBRARY_MANAGER,
            account_status=UserAccount.AccountStatus.ACTIVE,
            is_active=True,
        )
        labels_url = "/explore-3d/labels/"

        self.client.force_login(self.member)
        member_resp = self.client.get(labels_url)
        self.assertEqual(member_resp.status_code, 403)

        self.client.force_login(manager)
        manager_resp = self.client.get(labels_url)
        self.assertEqual(manager_resp.status_code, 200)
        body = manager_resp.content.decode("utf-8")
        self.assertIn("<svg", body)
        self.assertIn("RAFT A1", body)

        self.client.force_login(self.admin)
        admin_resp = self.client.get(f"{labels_url}?room={self.room.slug}")
        self.assertEqual(admin_resp.status_code, 200)
        self.assertIn("<svg", admin_resp.content.decode("utf-8"))

    def test_export_csv_utf8_bom_and_book_data(self):
        export_url = "/excel-sync/export-csv/"

        self.client.force_login(self.member)
        forbidden_resp = self.client.get(export_url)
        self.assertEqual(forbidden_resp.status_code, 403)

        self.client.force_login(self.admin)
        resp = self.client.get(export_url)
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/csv", resp["Content-Type"])
        self.assertIn(
            'filename="bibliotheca_odyssea_catalog.csv"',
            resp["Content-Disposition"],
        )
        raw = resp.content
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        text = raw.decode("utf-8-sig")
        self.assertIn("Camera,Raft,Titlu,Autor,Categorie,ISBN,An,Volum,Status,Nota_Imprumut", text)
        self.assertIn("Biblioteca,A1,Odiseea,Homer", text)
