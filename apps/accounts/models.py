import uuid

from django.contrib.auth import authenticate as django_authenticate
from django.contrib.auth.models import AbstractUser, UserManager
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class UserAccountManager(UserManager):
    """Custom manager ensuring superusers are ACTIVE ADMINISTRATOR accounts."""

    def create_user(self, username, email=None, password=None, **extra_fields):
        if not email:
            raise ValueError("Adresa de email este obligatorie.")
        email = self.normalize_email(email)
        extra_fields.setdefault("role", UserAccount.Role.REGISTERED_USER)
        extra_fields.setdefault("account_status", UserAccount.AccountStatus.PENDING)
        extra_fields.setdefault(
            "is_active",
            extra_fields["account_status"] == UserAccount.AccountStatus.ACTIVE,
        )
        return super().create_user(username, email=email, password=password, **extra_fields)

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields["role"] = UserAccount.Role.ADMINISTRATOR
        extra_fields["account_status"] = UserAccount.AccountStatus.ACTIVE
        extra_fields["email_verified"] = True
        extra_fields["is_active"] = True
        extra_fields["is_staff"] = True
        extra_fields["is_superuser"] = True
        return super().create_superuser(username, email=email, password=password, **extra_fields)


class UserAccount(AbstractUser):
    """Core user entity matching UML Class & Relational Database diagrams."""

    class Role(models.TextChoices):
        REGISTERED_USER = "REGISTERED_USER", "Utilizator Înregistrat"
        LIBRARY_MANAGER = "LIBRARY_MANAGER", "Manager Bibliotecă"
        ADMINISTRATOR = "ADMINISTRATOR", "Administrator"

    class AccountStatus(models.TextChoices):
        PENDING = "PENDING", "În așteptare"
        ACTIVE = "ACTIVE", "Activ"
        REJECTED = "REJECTED", "Respins"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.REGISTERED_USER,
        db_index=True,
    )
    account_status = models.CharField(
        max_length=15,
        choices=AccountStatus.choices,
        default=AccountStatus.PENDING,
        db_index=True,
    )
    email_verified = models.BooleanField(default=False)

    objects = UserAccountManager()

    class Meta:
        db_table = "user_account"
        ordering = ["-date_joined"]
        verbose_name = "Cont Utilizator"
        verbose_name_plural = "Conturi Utilizatori"

    def save(self, *args, **kwargs):
        self.is_active = self.account_status == self.AccountStatus.ACTIVE
        if self.role == self.Role.ADMINISTRATOR:
            self.is_staff = True
        super().save(*args, **kwargs)

    @property
    def password_hash(self) -> str:
        return self.password

    @property
    def is_admin(self) -> bool:
        return self.is_superuser or self.role == self.Role.ADMINISTRATOR

    @property
    def is_library_manager(self) -> bool:
        return self.role == self.Role.LIBRARY_MANAGER

    @property
    def can_manage_inventory(self) -> bool:
        return self.is_admin or self.is_library_manager

    @classmethod
    def register(cls, username: str, email: str, password: str) -> "UserAccount":
        """Create a PENDING Registered User account."""
        if cls.objects.filter(username__iexact=username).exists():
            raise ValidationError("Acest nume de utilizator este deja folosit.")
        if cls.objects.filter(email__iexact=email).exists():
            raise ValidationError("Această adresă de email este deja înregistrată.")
        user = cls.objects.create_user(
            username=username.strip(),
            email=email.strip().lower(),
            password=password,
            role=cls.Role.REGISTERED_USER,
            account_status=cls.AccountStatus.PENDING,
            is_active=False,
            email_verified=False,
        )
        return user

    @classmethod
    def authenticate(cls, request=None, *, username: str, password: str):
        return django_authenticate(request=request, username=username, password=password)

    def update_profile(self, *, first_name: str | None = None, last_name: str | None = None, email: str | None = None):
        if first_name is not None:
            self.first_name = first_name.strip()
        if last_name is not None:
            self.last_name = last_name.strip()
        if email is not None:
            new_email = email.strip().lower()
            if new_email != self.email and UserAccount.objects.filter(email__iexact=new_email).exclude(pk=self.pk).exists():
                raise ValidationError("Adresa de email este deja utilizată de un alt cont.")
            self.email = new_email
        self.save()
        return self

    def has_active_borrowing(self) -> bool:
        return self.borrowing_records.filter(status="ACTIVE").exists()

    def __str__(self) -> str:
        return f"{self.username} ({self.get_role_display()})"


class ActivityLog(models.Model):
    """Audit trail for registration, approval, borrowing, import, and 3D mapping."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        UserAccount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="activity_logs",
    )
    action = models.CharField(max_length=64, db_index=True)
    timestamp = models.DateTimeField(default=timezone.now, db_index=True)
    details = models.TextField(blank=True)

    class Meta:
        db_table = "activity_log"
        ordering = ["-timestamp"]
        verbose_name = "Jurnal Activitate"
        verbose_name_plural = "Jurnal Activități"

    @classmethod
    def log(cls, user, action: str, details: str = "") -> "ActivityLog":
        return cls.objects.create(user=user, action=action, details=details)

    def __str__(self) -> str:
        actor = self.user.username if self.user else "System"
        return f"[{self.timestamp:%Y-%m-%d %H:%M}] {actor}: {self.action}"
