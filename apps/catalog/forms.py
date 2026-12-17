from django import forms

from apps.catalog.models import Book
from apps.spatial.models import Room, Shelf


class BookForm(forms.ModelForm):
    """Form for creating and editing a physical Book with Room + Shelf code resolution."""

    room = forms.ModelChoiceField(
        queryset=Room.objects.all().order_by("display_order", "name"),
        required=False,
        label="Cameră",
        empty_label="Selectează camera...",
        widget=forms.Select(attrs={"class": "form-select stitch-input"}),
    )
    shelf_code = forms.CharField(
        max_length=60,
        required=False,
        label="Cod Raft",
        widget=forms.TextInput(
            attrs={
                "class": "form-control stitch-input font-mono",
                "placeholder": "ex: 40 JOS, 45, A1",
            }
        ),
    )

    class Meta:
        model = Book
        fields = [
            "shelf",
            "title",
            "author",
            "isbn",
            "category",
            "publication_year",
            "status",
            "volume_details",
            "physical_note",
            "description",
            "cover_image",
            "cover_image_url",
        ]
        widgets = {
            "shelf": forms.Select(attrs={"class": "form-select stitch-input"}),
            "title": forms.TextInput(
                attrs={
                    "class": "form-control stitch-input",
                    "placeholder": "Titlul complet al cărții",
                    "required": "required",
                }
            ),
            "author": forms.TextInput(
                attrs={
                    "class": "form-control stitch-input",
                    "placeholder": "Nume autor(i)",
                }
            ),
            "isbn": forms.TextInput(
                attrs={
                    "class": "form-control stitch-input font-mono",
                    "placeholder": "978-...",
                }
            ),
            "category": forms.TextInput(
                attrs={
                    "class": "form-control stitch-input",
                    "placeholder": "ex: Literatură, Istorie, Tehnică",
                }
            ),
            "publication_year": forms.NumberInput(
                attrs={
                    "class": "form-control stitch-input font-mono",
                    "placeholder": "ex: 2021",
                    "min": "1000",
                    "max": "2100",
                }
            ),
            "status": forms.Select(attrs={"class": "form-select stitch-input"}),
            "volume_details": forms.TextInput(
                attrs={
                    "class": "form-control stitch-input",
                    "placeholder": "ex: Vol. II, Ediția a III-a",
                }
            ),
            "physical_note": forms.TextInput(
                attrs={
                    "class": "form-control stitch-input",
                    "placeholder": "ex: Rândul de sus, copertă albastră",
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "class": "form-control stitch-input",
                    "rows": 3,
                    "placeholder": "Descriere sau rezumat...",
                }
            ),
            "cover_image": forms.ClearableFileInput(
                attrs={"class": "form-control stitch-input"}
            ),
            "cover_image_url": forms.URLInput(
                attrs={
                    "class": "form-control stitch-input",
                    "placeholder": "https://...",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["shelf"].required = False
        if self.instance and self.instance.pk and self.instance.shelf:
            self.fields["room"].initial = self.instance.shelf.room
            self.fields["shelf_code"].initial = self.instance.shelf.shelf_code

    def clean(self):
        cleaned_data = super().clean()
        room = cleaned_data.get("room")
        shelf_code = (cleaned_data.get("shelf_code") or "").strip()
        shelf = cleaned_data.get("shelf")

        if room and shelf_code:
            resolved_shelf, _ = Shelf.objects.get_or_create(
                room=room,
                shelf_code=shelf_code,
            )
            cleaned_data["shelf"] = resolved_shelf
        elif shelf_code and not room and not shelf:
            matched = Shelf.objects.filter(shelf_code__iexact=shelf_code).first()
            if matched:
                cleaned_data["shelf"] = matched
            else:
                self.add_error(
                    "room",
                    "Selectează camera pentru a asocia sau crea codul de raft.",
                )

        return cleaned_data
