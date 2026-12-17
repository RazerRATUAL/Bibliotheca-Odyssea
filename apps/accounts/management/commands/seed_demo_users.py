from django.core.management.base import BaseCommand

from apps.accounts.models import UserAccount


DEMO_USERS = [
    {
        "username": "admin",
        "email": "admin@bibliotheca.local",
        "password": "Admin1234!",
        "role": UserAccount.Role.ADMINISTRATOR,
        "account_status": UserAccount.AccountStatus.ACTIVE,
        "email_verified": True,
        "is_staff": True,
        "is_superuser": True,
        "first_name": "Elena",
        "last_name": "Administrator",
    },
    {
        "username": "manager",
        "email": "manager@bibliotheca.local",
        "password": "Manager1234!",
        "role": UserAccount.Role.LIBRARY_MANAGER,
        "account_status": UserAccount.AccountStatus.ACTIVE,
        "email_verified": True,
        "is_staff": False,
        "is_superuser": False,
        "first_name": "Mihai",
        "last_name": "Bibliotecar",
    },
    {
        "username": "alex",
        "email": "alex@bibliotheca.local",
        "password": "Reader1234!",
        "role": UserAccount.Role.REGISTERED_USER,
        "account_status": UserAccount.AccountStatus.ACTIVE,
        "email_verified": True,
        "is_staff": False,
        "is_superuser": False,
        "first_name": "Alex",
        "last_name": "Cititor",
    },
    {
        "username": "pending_guest",
        "email": "guest@bibliotheca.local",
        "password": "Guest1234!",
        "role": UserAccount.Role.REGISTERED_USER,
        "account_status": UserAccount.AccountStatus.PENDING,
        "email_verified": False,
        "is_staff": False,
        "is_superuser": False,
        "first_name": "Andrei",
        "last_name": "Oaspete",
    },
]


class Command(BaseCommand):
    help = "Idempotently seed demo users (admin, manager, alex, pending_guest)."

    def handle(self, *args, **options):
        created_count = 0
        updated_count = 0
        for spec in DEMO_USERS:
            user, created = UserAccount.objects.get_or_create(
                username=spec["username"],
                defaults={
                    "email": spec["email"],
                    "role": spec["role"],
                    "account_status": spec["account_status"],
                    "email_verified": spec["email_verified"],
                    "is_staff": spec["is_staff"],
                    "is_superuser": spec["is_superuser"],
                    "first_name": spec["first_name"],
                    "last_name": spec["last_name"],
                },
            )
            user.email = spec["email"]
            user.role = spec["role"]
            user.account_status = spec["account_status"]
            user.email_verified = spec["email_verified"]
            user.is_staff = spec["is_staff"]
            user.is_superuser = spec["is_superuser"]
            user.first_name = spec["first_name"]
            user.last_name = spec["last_name"]
            user.set_password(spec["password"])
            user.save()

            if created:
                created_count += 1
            else:
                updated_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Demo users seeded: {created_count} created, {updated_count} updated."
            )
        )
