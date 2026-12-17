from django.contrib import messages
from django.contrib.auth import login, logout
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import NoReverseMatch, reverse
from django.utils.http import url_has_allowed_host_and_scheme

from apps.catalog.models import Book
from apps.spatial.models import Room, Shelf

from .forms import LoginForm, ProfileForm, RegisterForm, RoomForm, ShelfForm
from .models import ActivityLog, UserAccount
from .permissions import active_user_required, admin_required
from .services import AuthService


def _safe_dashboard_url() -> str:
    try:
        return reverse("catalog:dashboard")
    except NoReverseMatch:
        return "/"


def _resolve_candidate_user(identifier: str) -> UserAccount | None:
    ident = (identifier or "").strip()
    if not ident:
        return None
    return UserAccount.objects.filter(
        Q(username__iexact=ident) | Q(email__iexact=ident)
    ).first()


def login_view(request):
    """Standalone Stitch-styled authentication portal."""
    if request.user.is_authenticated and request.user.account_status == UserAccount.AccountStatus.ACTIVE:
        return redirect(_safe_dashboard_url())

    form = LoginForm(request.POST or None)
    account_status_alert = None
    status_message = None

    if request.method == "POST" and form.is_valid():
        identifier = form.cleaned_data["username"]
        password = form.cleaned_data["password"]
        remember_me = form.cleaned_data["remember_me"]

        candidate = _resolve_candidate_user(identifier)
        auth_username = candidate.username if candidate else identifier
        user = UserAccount.authenticate(request=request, username=auth_username, password=password)

        if user is not None:
            login(request, user)
            request.session.set_expiry(1209600 if remember_me else 0)
            ActivityLog.log(user, "USER_LOGGED_IN", f"Autentificare reușită pentru {user.username}.")
            next_url = request.POST.get("next") or request.GET.get("next")
            if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
                return redirect(next_url)
            return redirect(_safe_dashboard_url())

        if candidate and candidate.check_password(password):
            if candidate.account_status == UserAccount.AccountStatus.PENDING:
                account_status_alert = "PENDING"
                status_message = (
                    "Contul tău este în așteptarea aprobării de către administrator. "
                    "Vei putea accesa biblioteca imediat după activare."
                )
            elif candidate.account_status == UserAccount.AccountStatus.REJECTED:
                account_status_alert = "REJECTED"
                status_message = (
                    "Cererea de înregistrare pentru acest cont a fost respinsă de administrator."
                )
        else:
            form.add_error(None, "Nume de utilizator, email sau parolă incorectă.")

    return render(
        request,
        "accounts/login.html",
        {
            "form": form,
            "account_status_alert": account_status_alert,
            "status_message": status_message,
            "total_books": Book.objects.count(),
            "next": request.GET.get("next", ""),
        },
    )


def register_view(request):
    """Standalone Stitch-styled guest registration view (creates PENDING account)."""
    if request.user.is_authenticated and request.user.account_status == UserAccount.AccountStatus.ACTIVE:
        return redirect(_safe_dashboard_url())

    form = RegisterForm(request.POST or None)
    registration_success = False

    if request.method == "POST" and form.is_valid():
        try:
            AuthService.register_guest(
                request=request,
                username=form.cleaned_data["username"],
                email=form.cleaned_data["email"],
                password=form.cleaned_data["password"],
            )
            registration_success = True
            form = RegisterForm()
        except ValidationError as exc:
            for msg in exc.messages:
                form.add_error(None, msg)

    return render(
        request,
        "accounts/register.html",
        {
            "form": form,
            "registration_success": registration_success,
            "total_books": Book.objects.count(),
        },
    )


def logout_view(request):
    """Sign out the current user and return to the login portal."""
    if request.user.is_authenticated:
        ActivityLog.log(request.user, "USER_LOGGED_OUT", f"Deconectare pentru {request.user.username}.")
    logout(request)
    return redirect("accounts:login")


def verify_email_view(request, uidb64: str, token: str):
    """Verify email address via signed token."""
    try:
        AuthService.verify_email(uidb64=uidb64, token=token)
        messages.success(request, "Adresa de email a fost verificată cu succes.")
    except ValidationError as exc:
        messages.error(request, exc.message if hasattr(exc, "message") else str(exc))
    return redirect("accounts:login")


@active_user_required
def profile_view(request):
    """User profile page showing account details, active borrowing, and personal activity."""
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        try:
            request.user.update_profile(
                first_name=form.cleaned_data["first_name"],
                last_name=form.cleaned_data["last_name"],
                email=form.cleaned_data["email"],
            )
            ActivityLog.log(request.user, "PROFILE_UPDATED", "Profil actualizat.")
            messages.success(request, "Profilul a fost actualizat.")
            return redirect("accounts:profile")
        except ValidationError as exc:
            for msg in exc.messages:
                form.add_error(None, msg)

    active_borrowing = (
        request.user.borrowing_records.filter(status="ACTIVE")
        .select_related("book", "book__shelf", "book__shelf__room")
        .first()
    )
    recent_logs = request.user.activity_logs.all()[:15]

    return render(
        request,
        "accounts/profile.html",
        {
            "form": form,
            "active_borrowing": active_borrowing,
            "recent_logs": recent_logs,
        },
    )


def _handle_manage_post(request):
    action = (request.POST.get("action") or "").strip()

    if action in ("approve_user", "reject_user"):
        decision = "APPROVE" if action == "approve_user" else "REJECT"
        user_id = request.POST.get("user_id")
        target = AuthService.approve_or_reject(request.user, user_id, decision)
        verb = "aprobat" if decision == "APPROVE" else "respins"
        messages.success(request, f"Contul {target.username} a fost {verb}.")
        return redirect("accounts:manage")

    if action == "update_role":
        user_id = request.POST.get("user_id")
        new_role = request.POST.get("role", "")
        target = AuthService.update_role(request.user, user_id, new_role)
        messages.success(request, f"Rolul pentru {target.username} a fost actualizat la {target.get_role_display()}.")
        return redirect("accounts:manage")

    if action == "create_room":
        room_form = RoomForm(request.POST, request.FILES)
        if room_form.is_valid():
            room = room_form.save()
            ActivityLog.log(request.user, "ROOM_CREATED", f"Cameră creată: {room.name}.")
            messages.success(request, f"Camera «{room.name}» a fost creată.")
        else:
            messages.error(request, "Date invalide pentru cameră.")
        return redirect("accounts:manage")

    if action == "update_room_glb":
        room = get_object_or_404(Room, pk=request.POST.get("room_id"))
        glb_file = request.FILES.get("model_3d_file")
        if not glb_file:
            messages.error(request, "Selectează un fișier .glb înainte de încărcare.")
            return redirect("accounts:manage")
        room.model_3d_file = glb_file
        room.save()
        ActivityLog.log(request.user, "ROOM_3D_UPDATED", f"Model 3D actualizat pentru {room.name}.")
        messages.success(request, f"Modelul 3D pentru «{room.name}» a fost încărcat.")
        return redirect("accounts:manage")

    if action == "delete_room":
        room = get_object_or_404(Room, pk=request.POST.get("room_id"))
        room_name = room.name
        room.delete()
        ActivityLog.log(request.user, "ROOM_DELETED", f"Cameră ștearsă: {room_name}.")
        messages.success(request, f"Camera «{room_name}» a fost ștearsă.")
        return redirect("accounts:manage")

    if action == "create_shelf":
        shelf_form = ShelfForm(request.POST)
        if shelf_form.is_valid():
            shelf = shelf_form.save()
            ActivityLog.log(request.user, "SHELF_CREATED", f"Raft creat: {shelf}.")
            messages.success(request, f"Raftul «{shelf.shelf_code}» a fost adăugat.")
        else:
            messages.error(request, "Date invalide pentru raft (codul poate fi duplicat în cameră).")
        return redirect("accounts:manage")

    if action == "delete_shelf":
        shelf = get_object_or_404(Shelf, pk=request.POST.get("shelf_id"))
        shelf_label = str(shelf)
        shelf.delete()
        ActivityLog.log(request.user, "SHELF_DELETED", f"Raft șters: {shelf_label}.")
        messages.success(request, f"Raftul «{shelf_label}» a fost șters.")
        return redirect("accounts:manage")

    messages.error(request, "Acțiune necunoscută.")
    return redirect("accounts:manage")


@admin_required
def manage_view(request):
    """Administrator console: user approvals, roles, Room/Shelf CRUD + .glb upload, ActivityLog."""
    if request.method == "POST":
        try:
            return _handle_manage_post(request)
        except (ValidationError, PermissionDenied) as exc:
            messages.error(request, exc.message if hasattr(exc, "message") else str(exc))
            return redirect("accounts:manage")

    return render(
        request,
        "accounts/manage.html",
        {
            "pending_users": UserAccount.objects.filter(
                account_status=UserAccount.AccountStatus.PENDING
            ).order_by("-date_joined"),
            "all_users": UserAccount.objects.all().order_by("username"),
            "roles": UserAccount.Role.choices,
            "rooms": Room.objects.prefetch_related("shelves").all(),
            "shelves": Shelf.objects.select_related("room").all(),
            "activity_logs": ActivityLog.objects.select_related("user").all()[:50],
            "room_form": RoomForm(),
            "shelf_form": ShelfForm(),
        },
    )
