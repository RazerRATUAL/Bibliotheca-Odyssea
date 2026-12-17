from django import forms
from django.contrib.auth.password_validation import validate_password

from apps.spatial.models import Room, Shelf

from .models import UserAccount


class LoginForm(forms.Form):
    """Authentication form accepting username or email."""

    username = forms.CharField(
        label="Nume utilizator sau Email",
        max_length=254,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "alex.popescu sau email@exemplu.ro",
                "autocomplete": "username",
                "autofocus": True,
            }
        ),
    )
    password = forms.CharField(
        label="Parolă",
        widget=forms.PasswordInput(
            attrs={
                "class": "form-control",
                "placeholder": "Introdu parola",
                "autocomplete": "current-password",
                "id": "id_password",
            }
        ),
    )
    remember_me = forms.BooleanField(
        label="Menține sesiunea activă",
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )


class RegisterForm(forms.Form):
    """Guest registration form creating a PENDING Registered User."""

    username = forms.CharField(
        label="Nume utilizator",
        max_length=150,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "alege un nume de utilizator",
                "autocomplete": "username",
            }
        ),
    )
    email = forms.EmailField(
        label="Adresă de email",
        widget=forms.EmailInput(
            attrs={
                "class": "form-control",
                "placeholder": "nume@exemplu.ro",
                "autocomplete": "email",
            }
        ),
    )
    password = forms.CharField(
        label="Parolă",
        min_length=8,
        widget=forms.PasswordInput(
            attrs={
                "class": "form-control",
                "placeholder": "Minim 8 caractere",
                "autocomplete": "new-password",
                "id": "id_password",
            }
        ),
    )
    password_confirm = forms.CharField(
        label="Confirmă parola",
        widget=forms.PasswordInput(
            attrs={
                "class": "form-control",
                "placeholder": "Repetă parola",
                "autocomplete": "new-password",
                "id": "id_password_confirm",
            }
        ),
    )

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password")
        password_confirm = cleaned.get("password_confirm")
        if password and password_confirm and password != password_confirm:
            self.add_error("password_confirm", "Parolele nu coincid.")
        if password:
            validate_password(password)
        return cleaned


class ProfileForm(forms.ModelForm):
    """Form for active users to update personal profile details."""

    class Meta:
        model = UserAccount
        fields = ["first_name", "last_name", "email"]
        labels = {
            "first_name": "Prenume",
            "last_name": "Nume",
            "email": "Adresă de email",
        }
        widgets = {
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
        }


class RoomForm(forms.ModelForm):
    """Admin form for creating/updating a Room and uploading its .glb 3D model."""

    class Meta:
        model = Room
        fields = [
            "name",
            "excel_sheet_name",
            "subtitle",
            "icon_name",
            "description",
            "model_3d_file",
            "display_order",
        ]
        labels = {
            "name": "Nume cameră",
            "excel_sheet_name": "Foaie Excel asociată",
            "subtitle": "Subtitlu",
            "icon_name": "Iconiță Material",
            "description": "Descriere",
            "model_3d_file": "Model 3D (.glb)",
            "display_order": "Ordine afișare",
        }
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "excel_sheet_name": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "subtitle": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "icon_name": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "description": forms.Textarea(attrs={"class": "form-control form-control-sm", "rows": 2}),
            "model_3d_file": forms.ClearableFileInput(attrs={"class": "form-control form-control-sm", "accept": ".glb,.gltf"}),
            "display_order": forms.NumberInput(attrs={"class": "form-control form-control-sm"}),
        }


class ShelfForm(forms.ModelForm):
    """Admin form for creating a Shelf with 3D spatial coordinates."""

    class Meta:
        model = Shelf
        fields = [
            "room",
            "shelf_code",
            "description",
            "position_x",
            "position_y",
            "position_z",
            "mesh_name",
        ]
        labels = {
            "room": "Cameră",
            "shelf_code": "Cod raft",
            "description": "Descriere",
            "position_x": "Coordonata X",
            "position_y": "Coordonata Y",
            "position_z": "Coordonata Z",
            "mesh_name": "Nume mesh 3D (.glb)",
        }
        widgets = {
            "room": forms.Select(attrs={"class": "form-select form-select-sm"}),
            "shelf_code": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "description": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "position_x": forms.NumberInput(attrs={"class": "form-control form-control-sm", "step": "0.001"}),
            "position_y": forms.NumberInput(attrs={"class": "form-control form-control-sm", "step": "0.001"}),
            "position_z": forms.NumberInput(attrs={"class": "form-control form-control-sm", "step": "0.001"}),
            "mesh_name": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
        }
