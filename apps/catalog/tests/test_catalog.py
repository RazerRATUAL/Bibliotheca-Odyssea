from decimal import Decimal
from unittest.mock import patch

from django.http import HttpResponse
from django.test import TestCase, override_settings
from django.urls import include, path, reverse

from apps.accounts.models import UserAccount
from apps.borrowing.models import BorrowingRecord
from apps.catalog.models import Book
from apps.spatial.models import Room, Shelf


def _stub_view(request, *args, **kwargs):
    return HttpResponse("ok")


_accounts_patterns = (
    [
        path("login/", _stub_view, name="login"),
        path("register/", _stub_view, name="register"),
        path("logout/", _stub_view, name="logout"),
        path("profile/", _stub_view, name="profile"),
        path("manage/", _stub_view, name="manage"),
    ],
    "accounts",
)
_spatial_patterns = ([path("3d/", _stub_view, name="explore_3d")], "spatial")
_borrowing_patterns = (
    [
        path("tracker/", _stub_view, name="tracker"),
        path("borrow/<uuid:book_id>/", _stub_view, name="borrow"),
        path("return/<uuid:record_id>/", _stub_view, name="return"),
    ],
    "borrowing",
)
_importer_patterns = ([path("sync/", _stub_view, name="sync_console")], "importer")

urlpatterns = [
    path("", include("apps.catalog.urls")),
    path("accounts/", include(_accounts_patterns)),
    path("spatial/", include(_spatial_patterns)),
    path("borrowing/", include(_borrowing_patterns)),
    path("importer/", include(_importer_patterns)),
]


@override_settings(ROOT_URLCONF=__name__)
class CatalogModuleTests(TestCase):
    def setUp(self):
        self.room = Room.objects.create(
            name="Sufragerie",
            slug="sufragerie",
            subtitle="Colecția principală",
            display_order=1,
        )
        self.shelf = Shelf.objects.create(
            room=self.room,
            shelf_code="40 JOS",
            position_x=Decimal("1.500"),
            position_y=Decimal("0.800"),
            position_z=Decimal("-2.250"),
            mesh_name="Shelf_40_JOS",
        )
        self.book_available = Book.objects.create(
            shelf=self.shelf,
            title="Odiseea",
            author="Homer",
            isbn="9780140268867",
            category="Clasică",
            status=Book.BookStatus.AVAILABLE,
            physical_note="Rândul 2",
        )
        self.book_borrowed = Book.objects.create(
            shelf=self.shelf,
            title="Iliada",
            author="Homer",
            category="Clasică",
            status=Book.BookStatus.BORROWED,
        )

        self.reader = UserAccount.objects.create_user(
            username="reader1",
            email="reader1@example.com",
            password="StrongPassword123!",
            role=UserAccount.Role.REGISTERED_USER,
            account_status=UserAccount.AccountStatus.ACTIVE,
            is_active=True,
        )
        self.manager = UserAccount.objects.create_user(
            username="manager1",
            email="manager1@example.com",
            password="StrongPassword123!",
            role=UserAccount.Role.LIBRARY_MANAGER,
            account_status=UserAccount.AccountStatus.ACTIVE,
            is_active=True,
        )
        self.active_loan = BorrowingRecord.objects.create(
            user=self.reader,
            book=self.book_borrowed,
            status=BorrowingRecord.BorrowingStatus.ACTIVE,
        )

    def test_guest_read_only_dashboard_and_protected_routes(self):
        resp = self.client.get(reverse("catalog:dashboard"), {"q": "Odiseea"})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Odiseea")
        self.assertContains(resp, "Iliada")
        self.assertContains(resp, "Autentifică-te pentru împrumut")
        self.assertNotContains(resp, "Adaugă Carte")
        self.assertNotContains(resp, "În întârziere")

        detail_resp = self.client.get(
            reverse("catalog:book_detail", args=[self.book_available.id])
        )
        self.assertEqual(detail_resp.status_code, 302)

        api_resp = self.client.get(reverse("catalog:api_search"), {"q": "Odiseea"})
        self.assertEqual(api_resp.status_code, 401)

    def test_registered_user_search_detail_and_location_api(self):
        self.client.force_login(self.reader)

        resp = self.client.get(
            reverse("catalog:dashboard"),
            {"q": "Odiseea", "status": "AVAILABLE", "room": "sufragerie", "sort": "title"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["filtered_count"], 1)
        self.assertEqual([b.title for b in resp.context["books"]], ["Odiseea"])
        self.assertContains(resp, "Odiseea")

        detail_resp = self.client.get(
            reverse("catalog:book_detail", args=[self.book_available.id])
        )
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, "Localizează în 3D")

        search_resp = self.client.get(reverse("catalog:api_search"), {"q": "40 JOS"})
        self.assertEqual(search_resp.status_code, 200)
        payload = search_resp.json()
        self.assertEqual(payload["count"], 2)

        loc_resp = self.client.get(
            reverse("catalog:api_location", args=[self.book_available.id])
        )
        self.assertEqual(loc_resp.status_code, 200)
        loc_data = loc_resp.json()
        self.assertEqual(loc_data["book"]["title"], "Odiseea")
        self.assertEqual(loc_data["shelf"]["shelf_code"], "40 JOS")
        self.assertEqual(loc_data["shelf"]["mesh_name"], "Shelf_40_JOS")
        self.assertEqual(loc_data["room"]["slug"], "sufragerie")

        # Registered user cannot create or enrich
        create_resp = self.client.post(
            reverse("catalog:book_create"),
            {"title": "Forbidden Book", "status": Book.BookStatus.AVAILABLE},
        )
        self.assertEqual(create_resp.status_code, 403)

    def test_manager_create_edit_delete_and_enrich(self):
        self.client.force_login(self.manager)

        create_resp = self.client.post(
            reverse("catalog:book_create"),
            {
                "room": str(self.room.id),
                "shelf_code": "45 SUS",
                "title": "Dune",
                "author": "Frank Herbert",
                "category": "SF",
                "publication_year": "1965",
                "status": Book.BookStatus.AVAILABLE,
                "physical_note": "Ediție cartonată",
            },
        )
        self.assertEqual(create_resp.status_code, 302)
        created = Book.objects.get(title="Dune")
        self.assertEqual(created.shelf.shelf_code, "45 SUS")
        self.assertEqual(created.shelf.room, self.room)

        edit_resp = self.client.post(
            reverse("catalog:book_edit", args=[created.id]),
            {
                "room": str(self.room.id),
                "shelf_code": "45 SUS",
                "title": "Dune (Ediție Revizuită)",
                "author": "Frank Herbert",
                "status": Book.BookStatus.AVAILABLE,
            },
        )
        self.assertEqual(edit_resp.status_code, 302)
        created.refresh_from_db()
        self.assertEqual(created.title, "Dune (Ediție Revizuită)")

        with patch(
            "apps.catalog.services.MetadataEnrichmentService._fetch_json",
            return_value={
                "docs": [
                    {
                        "isbn": ["9780441172719"],
                        "cover_i": 123456,
                        "subject": ["Science Fiction"],
                    }
                ]
            },
        ):
            enrich_resp = self.client.post(
                reverse("catalog:api_enrich", args=[created.id])
            )
            self.assertEqual(enrich_resp.status_code, 200)
            self.assertTrue(enrich_resp.json()["success"])
            created.refresh_from_db()
            self.assertEqual(created.isbn, "9780441172719")
            self.assertIn("123456", created.cover_image_url)

        # Cannot delete borrowed book
        del_borrowed = self.client.post(
            reverse("catalog:book_delete", args=[self.book_borrowed.id])
        )
        self.assertEqual(del_borrowed.status_code, 302)
        self.assertTrue(Book.objects.filter(id=self.book_borrowed.id).exists())

        # Can delete available book
        del_ok = self.client.post(
            reverse("catalog:book_delete", args=[created.id])
        )
        self.assertEqual(del_ok.status_code, 302)
        self.assertFalse(Book.objects.filter(id=created.id).exists())

    def test_category_filtering_on_dashboard_and_api_search(self):
        history_book = Book.objects.create(
            shelf=self.shelf,
            title="Istoria Românilor",
            author="Nicolae Iorga",
            category="Istorie",
            status=Book.BookStatus.AVAILABLE,
        )
        self.client.force_login(self.reader)

        dash_resp = self.client.get(
            reverse("catalog:dashboard"),
            {"category": "Istorie"},
        )
        self.assertEqual(dash_resp.status_code, 200)
        self.assertEqual(dash_resp.context["selected_category"], "Istorie")
        self.assertEqual(dash_resp.context["filtered_count"], 1)
        self.assertEqual([b.id for b in dash_resp.context["books"]], [history_book.id])
        self.assertContains(dash_resp, "Istoria Românilor")
        self.assertContains(dash_resp, "Clasică (2)")
        self.assertContains(dash_resp, "Istorie (1)")

        api_resp = self.client.get(
            reverse("catalog:api_search"),
            {"category": "Istorie"},
        )
        self.assertEqual(api_resp.status_code, 200)
        payload = api_resp.json()
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["results"][0]["title"], "Istoria Românilor")

    def test_active_loan_banner_on_dashboard(self):
        self.client.force_login(self.reader)
        resp = self.client.get(reverse("catalog:dashboard"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["user_active_loan"], self.active_loan)
        self.assertContains(resp, "stitch-active-loan-banner")
        self.assertContains(resp, f"Ai împrumutată cartea «{self.book_borrowed.title}»")
        self.assertContains(resp, f"?book={self.book_borrowed.id}")
        self.assertContains(
            resp,
            reverse("borrowing:return", args=[self.active_loan.id]),
        )
        self.assertContains(resp, "Restituie acum")

        self.client.force_login(self.manager)
        mgr_resp = self.client.get(reverse("catalog:dashboard"))
        self.assertEqual(mgr_resp.status_code, 200)
        self.assertIsNone(mgr_resp.context["user_active_loan"])
        self.assertNotContains(mgr_resp, "stitch-active-loan-banner")
