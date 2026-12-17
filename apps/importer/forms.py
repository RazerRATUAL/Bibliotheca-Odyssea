from pathlib import Path

from django import forms
from django.core.exceptions import ValidationError


class ExcelImportForm(forms.Form):
    """Form for uploading .xls or .xlsx catalog workbooks."""

    file = forms.FileField(
        label="Fișier Excel (.xls / .xlsx)",
        required=False,
        widget=forms.ClearableFileInput(
            attrs={
                "class": "form-control",
                "accept": ".xls,.xlsx,application/vnd.ms-excel,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            }
        ),
        help_text="Selectează un fișier .xls (ex. biblioteca.xls) sau .xlsx.",
    )

    def clean_file(self):
        uploaded = self.cleaned_data.get("file")
        if not uploaded:
            return None
        ext = Path(uploaded.name).suffix.lower()
        if ext not in {".xls", ".xlsx"}:
            raise ValidationError("Doar fișierele .xls și .xlsx sunt acceptate.")
        if uploaded.size > 25 * 1024 * 1024:
            raise ValidationError("Fișierul depășește limita maximă de 25 MB.")
        return uploaded
