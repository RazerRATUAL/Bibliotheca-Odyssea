from django.contrib import admin
from django.core import mail
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import include, path, reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.accounts.models import ActivityLog, UserAccount
from apps.accounts.services import AuthService

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("apps.accounts.urls")),
]


@override_settings(
    ROOT_URLCONF="apps.accounts.tests.test_accounts",
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class AuthServiceTests(TestCase):
    def setUp(self):
        self.admin_user = UserAccount.objects.create_superuser(
            username="admin_test",
            email="admin_test@bibliotheca.local",
            password="AdminPassword123!",
        )

    def test_register_guest_creates_pending_user_logs_and_sends_email(self):
        user = AuthService.register_guest(
            request=None,
            username="guest1",
            email="guest1@example.com",
            password="GuestPassword123!",
        )
        self.assertEqual(user.account_status, UserAccount.AccountStatus.PENDING)
        self.assertFalse(user.is_active)
        self.assertFalse(user.email_verified)
        self.assertEqual(user.role, UserAccount.Role.REGISTERED_USER)
        self.assertTrue(
            ActivityLog.objects.filter(user=user, action="USER_REGISTERED").exists()
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/accounts/verify-email/", mail.outbox[0].body)

    def test_verify_email_valid_and_invalid_token(self):
        user = AuthService.register_guest(
            request=None,
            username="guest_verify",
            email="verify@example.com",
            password="GuestPassword123!",
        )
        # Extract uidb64 and token from the sent email URL
        body = mail.outbox[0].body
        verify_line = [line for line in body.splitlines() if "/accounts/verify-email/" in line][0]
        parts = verify_line.strip().rstrip("/").split("/")
        uidb64, token = parts[-2], parts[-1]

        verified = AuthService.verify_email(uidb64, token)
        self.assertTrue(verified.email_verified)
        self.assertTrue(
            ActivityLog.objects.filter(user=user, action="EMAIL_VERIFIED").exists()
        )

        with self.assertRaises(ValidationError):
            AuthService.verify_email(
                urlsafe_base64_encode(force_bytes(user.pk)), "bad-token"
            )

    def test_approve_and_reject_user(self):
        pending = UserAccount.register("pending_u", "pending_u@example.com", "Pass1234!")
        approved = AuthService.approve_or_reject(self.admin_user, pending.pk, "APPROVE")
        self.assertEqual(approved.account_status, UserAccount.AccountStatus.ACTIVE)
        self.assertTrue(approved.is_active)
        self.assertTrue(
            ActivityLog.objects.filter(user=self.admin_user, action="USER_APPROVED").exists()
        )

        rejected = AuthService.approve_or_reject(self.admin_user, pending.pk, "REJECT")
        self.assertEqual(rejected.account_status, UserAccount.AccountStatus.REJECTED)
        self.assertFalse(rejected.is_active)
        self.assertTrue(
            ActivityLog.objects.filter(user=self.admin_user, action="USER_REJECTED").exists()
        )

    def test_non_admin_cannot_approve_or_update_role(self):
        reader = UserAccount.objects.create_user(
            username="reader1",
            email="reader1@example.com",
            password="Pass1234!",
            account_status=UserAccount.AccountStatus.ACTIVE,
        )
        target = UserAccount.register("target_u", "target_u@example.com", "Pass1234!")

        with self.assertRaises(PermissionDenied):
            AuthService.approve_or_reject(reader, target.pk, "APPROVE")

        with self.assertRaises(PermissionDenied):
            AuthService.update_role(reader, target.pk, UserAccount.Role.LIBRARY_MANAGER)

    def test_update_role_updates_is_staff_for_admin(self):
        reader = UserAccount.objects.create_user(
            username="reader2",
            email="reader2@example.com",
            password="Pass1234!",
            account_status=UserAccount.AccountStatus.ACTIVE,
        )
        updated = AuthService.update_role(
            self.admin_user, reader.pk, UserAccount.Role.ADMINISTRATOR
        )
        self.assertEqual(updated.role, UserAccount.Role.ADMINISTRATOR)
        self.assertTrue(updated.is_staff)
        self.assertTrue(
            ActivityLog.objects.filter(user=self.admin_user, action="USER_ROLE_UPDATED").exists()
        )


@override_settings(
    ROOT_URLCONF="apps.accounts.tests.test_accounts",
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class AuthViewsAndSeedTests(TestCase):
    def test_login_shows_pending_and_rejected_alerts(self):
        UserAccount.register("pend_login", "pend_login@example.com", "Pass1234!")
        resp = self.client.post(
            reverse("accounts:login"),
            {"username": "pend_login", "password": "Pass1234!"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "PENDING")

        rej = UserAccount.register("rej_login", "rej_login@example.com", "Pass1234!")
        rej.account_status = UserAccount.AccountStatus.REJECTED
        rej.save()
        resp2 = self.client.post(
            reverse("accounts:login"),
            {"username": "rej_login@example.com", "password": "Pass1234!"},
        )
        self.assertEqual(resp2.status_code, 200)
        self.assertContains(resp2, "REJECTED")

    def test_active_user_can_login_with_email_and_logout(self):
        UserAccount.objects.create_user(
            username="active_reader",
            email="active_reader@example.com",
            password="ReaderPassword123!",
            account_status=UserAccount.AccountStatus.ACTIVE,
        )
        resp = self.client.post(
            reverse("accounts:login"),
            {"username": "active_reader@example.com", "password": "ReaderPassword123!"},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(self.client.session.get("_auth_user_id"))

        logout_resp = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(logout_resp, reverse("accounts:login"))
        self.assertFalse(self.client.session.get("_auth_user_id"))

    def test_register_view_creates_pending_user(self):
        resp = self.client.post(
            reverse("accounts:register"),
            {
                "username": "new_guest",
                "email": "new_guest@example.com",
                "password": "StrongPassword123!",
                "password_confirm": "StrongPassword123!",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(UserAccount.objects.filter(username="new_guest").exists())
        self.assertContains(resp, "PENDING")

    def test_seed_demo_users_is_idempotent(self):
        call_command("seed_demo_users")
        call_command("seed_demo_users")
        self.assertEqual(UserAccount.objects.filter(username="admin").count(), 1)
        self.assertEqual(UserAccount.objects.filter(username="manager").count(), 1)
        self.assertEqual(UserAccount.objects.filter(username="alex").count(), 1)
        self.assertEqual(UserAccount.objects.filter(username="pending_guest").count(), 1)
        self.assertEqual(
            UserAccount.objects.get(username="pending_guest").account_status,
            UserAccount.AccountStatus.PENDING,
        )
