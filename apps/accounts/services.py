from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.urls import NoReverseMatch, reverse
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from .models import ActivityLog, UserAccount


class AuthService:
    """Business logic for guest registration, email verification, and admin approvals."""

    @staticmethod
    def register_guest(request, username: str, email: str, password: str) -> UserAccount:
        user = UserAccount.register(username=username, email=email, password=password)
        ActivityLog.log(
            user,
            "USER_REGISTERED",
            f"Cont înregistrat pentru {user.username} ({user.email}), în așteptare aprobare.",
        )

        uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        try:
            verify_path = reverse(
                "accounts:verify_email",
                kwargs={"uidb64": uidb64, "token": token},
            )
        except NoReverseMatch:
            verify_path = f"/accounts/verify-email/{uidb64}/{token}/"

        verify_url = (
            request.build_absolute_uri(verify_path) if request is not None else verify_path
        )

        send_mail(
            subject="Bibliotheca Odyssea — Confirmare adresă de email",
            message=(
                f"Bun venit la Bibliotheca Odyssea, {user.username}!\n\n"
                f"Te rugăm să confirmi adresa de email accesând linkul de mai jos:\n"
                f"{verify_url}\n\n"
                "Contul tău va deveni activ după aprobarea administratorului bibliotecii."
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
            fail_silently=False,
        )
        return user

    @staticmethod
    def verify_email(uidb64: str, token: str) -> UserAccount:
        try:
            uid = force_str(urlsafe_base64_decode(uidb64))
            user = UserAccount.objects.get(pk=uid)
        except (TypeError, ValueError, OverflowError, UserAccount.DoesNotExist) as exc:
            raise ValidationError("Link de verificare invalid sau expirat.") from exc

        if not default_token_generator.check_token(user, token):
            raise ValidationError("Token de verificare invalid sau expirat.")

        if not user.email_verified:
            user.email_verified = True
            user.save(update_fields=["email_verified"])

        ActivityLog.log(
            user,
            "EMAIL_VERIFIED",
            f"Adresa de email {user.email} a fost verificată.",
        )
        return user

    @staticmethod
    def approve_or_reject(admin_user: UserAccount, user_id, decision: str) -> UserAccount:
        if not admin_user or not admin_user.is_admin:
            raise PermissionDenied("Doar administratorul poate aproba sau respinge conturi.")

        normalized = (decision or "").strip().upper()
        if normalized not in ("APPROVE", "REJECT"):
            raise ValidationError("Decizie invalidă. Folosește APPROVE sau REJECT.")

        try:
            target = UserAccount.objects.get(pk=user_id)
        except UserAccount.DoesNotExist as exc:
            raise ValidationError("Utilizatorul nu a fost găsit.") from exc

        if normalized == "APPROVE":
            target.account_status = UserAccount.AccountStatus.ACTIVE
            target.is_active = True
            target.save()
            ActivityLog.log(
                admin_user,
                "USER_APPROVED",
                f"Contul {target.username} a fost aprobat.",
            )
        else:
            target.account_status = UserAccount.AccountStatus.REJECTED
            target.is_active = False
            target.save()
            ActivityLog.log(
                admin_user,
                "USER_REJECTED",
                f"Contul {target.username} a fost respins.",
            )
        return target

    @staticmethod
    def update_role(admin_user: UserAccount, user_id, new_role: str) -> UserAccount:
        if not admin_user or not admin_user.is_admin:
            raise PermissionDenied("Doar administratorul poate modifica rolurile utilizatorilor.")

        if new_role not in UserAccount.Role.values:
            raise ValidationError("Rol invalid.")

        try:
            target = UserAccount.objects.get(pk=user_id)
        except UserAccount.DoesNotExist as exc:
            raise ValidationError("Utilizatorul nu a fost găsit.") from exc

        target.role = new_role
        target.is_staff = new_role == UserAccount.Role.ADMINISTRATOR or target.is_superuser
        target.save()
        ActivityLog.log(
            admin_user,
            "USER_ROLE_UPDATED",
            f"Rolul utilizatorului {target.username} a fost schimbat în {new_role}.",
        )
        return target
