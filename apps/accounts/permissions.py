from functools import wraps

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import redirect

from .models import UserAccount


def _is_active_member(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and user.account_status == UserAccount.AccountStatus.ACTIVE
    )


def active_user_required(view_func):
    """Require an authenticated ACTIVE user (Registered User, Manager, or Admin)."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            if request.path.startswith("/api/"):
                return JsonResponse({"error": "Autentificare necesară."}, status=401)
            return redirect("accounts:login")
        if request.user.account_status != UserAccount.AccountStatus.ACTIVE:
            if request.path.startswith("/api/"):
                return JsonResponse({"error": "Contul nu este activ."}, status=403)
            messages.warning(request, "Contul tău trebuie să fie aprobat de administrator.")
            return redirect("accounts:login")
        return view_func(request, *args, **kwargs)

    return _wrapped


def role_required(*allowed_roles):
    """Require an authenticated ACTIVE user with one of the specified roles."""

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                if request.path.startswith("/api/"):
                    return JsonResponse({"error": "Autentificare necesară."}, status=401)
                return redirect("accounts:login")
            if not _is_active_member(request.user):
                if request.path.startswith("/api/"):
                    return JsonResponse({"error": "Cont inactiv."}, status=403)
                raise PermissionDenied("Contul nu este activ.")
            if request.user.is_superuser or request.user.role in allowed_roles:
                return view_func(request, *args, **kwargs)
            if request.path.startswith("/api/"):
                return JsonResponse({"error": "Permisiuni insuficiente."}, status=403)
            raise PermissionDenied("Nu ai permisiunea necesară pentru această acțiune.")

        return _wrapped

    return decorator


manager_or_admin_required = role_required(
    UserAccount.Role.LIBRARY_MANAGER,
    UserAccount.Role.ADMINISTRATOR,
)

admin_required = role_required(UserAccount.Role.ADMINISTRATOR)


class RoleRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """CBV mixin enforcing ACTIVE status and allowed roles."""

    allowed_roles: tuple[str, ...] = ()

    def test_func(self):
        user = self.request.user
        if not _is_active_member(user):
            return False
        if not self.allowed_roles:
            return True
        return user.is_superuser or user.role in self.allowed_roles
