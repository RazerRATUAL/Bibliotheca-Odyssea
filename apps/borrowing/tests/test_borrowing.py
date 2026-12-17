import json

from django.contrib import admin
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase, override_settings
from django.urls import include, path, reverse

from apps.accounts.models import ActivityLog, UserAccount
from apps.borrowing.models import BorrowingRecord
from apps.borrowing.services import BorrowingService
from apps.catalog.models import Book
from apps.spatial.models import Room, Shelf

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("apps.accounts.urls")),
    path("borrowing/", include("apps.borrowing.urls")),
]


@override_settings(ROOT_URLCONF="apps.borrowing.tests.test_borrowing")
class BorrowingServiceTests(TestCase):
    def setUp(self):
        self.room = Room.objects.create(name="Camera 1", slug="camera-1")
        self.shelf = Shelf.objects.create(room=self.room, shelf_code="A1")
        self.book1 = Book.objects.create(
            shelf=self.shelf,
            title="Odiseea",
            author="Homer",
            status=Book.BookStatus.AVAILABLE,
        )
        self.book2 = Book.objects.create(
            shelf=self.shelf,
            title="Iliada",
            author="Homer",
            status=Book.BookStatus.AVAILABLE,
        )
        self.legacy_book = Book.objects.create(
            shelf=self.shelf,
            title="Carte Veche",
            author="Anonim",
            status=Book.BookStatus.UNAVAILABLE,
            legacy_loan_note="Împrumutată în 2022",
        )

        self.reader = UserAccount.objects.create_user(
            username="reader",
            email="reader@bibliotheca.local",
            password="Password123!",
            role=UserAccount.Role.REGISTERED_USER,
            account_status=UserAccount.AccountStatus.ACTIVE,
        )
        self.other_reader = UserAccount.objects.create_user(
            username="other_reader",
            email="other@bibliotheca.local",
            password="Password123!",
            role=UserAccount.Role.REGISTERED_USER,
            account_status=UserAccount.AccountStatus.ACTIVE,
        )
        self.pending_user = UserAccount.objects.create_user(
            username="pending",
            email="pending@bibliotheca.local",
            password="Password123!",
            role=UserAccount.Role.REGISTERED_USER,
            account_status=UserAccount.AccountStatus.PENDING,
        )
        self.manager = UserAccount.objects.create_user(
            username="manager",
            email="manager@bibliotheca.local",
            password="Password123!",
            role=UserAccount.Role.LIBRARY_MANAGER,
            account_status=UserAccount.AccountStatus.ACTIVE,
        )

    def test_borrow_and_return_lifecycle(self):
        record = BorrowingService.borrow(self.reader.pk, self.book1.pk)
        self.book1.refresh_from_db()

        self.assertEqual(record.status, BorrowingRecord.BorrowingStatus.ACTIVE)
        self.assertEqual(self.book1.status, Book.BookStatus.BORROWED)
        self.assertTrue(
            ActivityLog.objects.filter(user=self.reader, action="BOOK_BORROWED").exists()
        )

        returned = BorrowingService.return_book(self.reader, record.pk)
        self.book1.refresh_from_db()

        self.assertEqual(returned.status, BorrowingRecord.BorrowingStatus.RETURNED)
        self.assertIsNotNone(returned.return_date)
        self.assertEqual(self.book1.status, Book.BookStatus.AVAILABLE)
        self.assertTrue(
            ActivityLog.objects.filter(user=self.reader, action="BOOK_RETURNED").exists()
        )

    def test_user_cannot_borrow_two_books_simultaneously(self):
        BorrowingService.borrow(self.reader.pk, self.book1.pk)
        with self.assertRaises(ValidationError):
            BorrowingService.borrow(self.reader.pk, self.book2.pk)

    def test_second_user_cannot_borrow_already_borrowed_book(self):
        BorrowingService.borrow(self.reader.pk, self.book1.pk)
        with self.assertRaises(ValidationError):
            BorrowingService.borrow(self.other_reader.pk, self.book1.pk)

    def test_pending_user_cannot_borrow(self):
        with self.assertRaises(ValidationError):
            BorrowingService.borrow(self.pending_user.pk, self.book1.pk)

    def test_other_reader_cannot_return_someone_elses_book_but_manager_can(self):
        record = BorrowingService.borrow(self.reader.pk, self.book1.pk)
        with self.assertRaises(PermissionDenied):
            BorrowingService.return_book(self.other_reader, record.pk)

        returned = BorrowingService.return_book(self.manager, record.pk)
        self.assertEqual(returned.status, BorrowingRecord.BorrowingStatus.RETURNED)

    def test_reconcile_legacy_loan_manager_only(self):
        with self.assertRaises(PermissionDenied):
            BorrowingService.reconcile_legacy_loan(self.reader, self.legacy_book.pk)

        reconciled = BorrowingService.reconcile_legacy_loan(self.manager, self.legacy_book.pk)
        self.assertEqual(reconciled.status, Book.BookStatus.AVAILABLE)
        self.assertEqual(reconciled.legacy_loan_note, "")
        self.assertTrue(
            ActivityLog.objects.filter(user=self.manager, action="LEGACY_LOAN_RECONCILED").exists()
        )

    def test_api_borrow_and_api_return_endpoints(self):
        self.client.force_login(self.reader)
        borrow_resp = self.client.post(
            reverse("borrowing:api_borrow"),
            data=json.dumps({"book_id": str(self.book1.pk)}),
            content_type="application/json",
        )
        self.assertEqual(borrow_resp.status_code, 201)
        payload = borrow_resp.json()
        self.assertEqual(payload["book_status"], Book.BookStatus.BORROWED)

        return_resp = self.client.post(
            reverse("borrowing:api_return"),
            data=json.dumps({"record_id": payload["record_id"]}),
            content_type="application/json",
        )
        self.assertEqual(return_resp.status_code, 200)
        self.assertEqual(return_resp.json()["book_status"], Book.BookStatus.AVAILABLE)
