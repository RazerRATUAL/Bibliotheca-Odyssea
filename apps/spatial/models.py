import uuid
from decimal import Decimal

from django.db import models
from django.utils.text import slugify


class Room(models.Model):
    """Physical library room mapped to an Excel sheet and a 3D Blender .glb model."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=120, unique=True)
    excel_sheet_name = models.CharField(max_length=120, blank=True, db_index=True)
    subtitle = models.CharField(max_length=120, blank=True)
    icon_name = models.CharField(max_length=50, default="menu_book")
    description = models.TextField(blank=True)
    model_3d_file = models.FileField(upload_to="models_3d/", blank=True, null=True)
    model_3d_url = models.CharField(max_length=500, blank=True)
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "room"
        ordering = ["display_order", "name"]
        verbose_name = "Cameră"
        verbose_name_plural = "Camere"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)
        if self.model_3d_file and self.model_3d_url != self.model_3d_file.url:
            Room.objects.filter(pk=self.pk).update(model_3d_url=self.model_3d_file.url)
            self.model_3d_url = self.model_3d_file.url

    def get_shelves(self):
        return self.shelves.all().order_by("shelf_code")

    def __str__(self) -> str:
        return self.name


class Shelf(models.Model):
    """Physical shelf inside a Room with 3D spatial coordinates and optional .glb mesh name."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="shelves")
    shelf_code = models.CharField(max_length=60)
    description = models.CharField(max_length=255, blank=True)
    position_x = models.DecimalField(max_digits=8, decimal_places=3, default=Decimal("0.000"))
    position_y = models.DecimalField(max_digits=8, decimal_places=3, default=Decimal("0.000"))
    position_z = models.DecimalField(max_digits=8, decimal_places=3, default=Decimal("0.000"))
    mesh_name = models.CharField(max_length=120, blank=True)

    class Meta:
        db_table = "shelf"
        ordering = ["room", "shelf_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["room", "shelf_code"],
                name="uniq_shelf_code_per_room",
            )
        ]
        verbose_name = "Raft"
        verbose_name_plural = "Rafturi"

    def update_position(self, x, y, z, mesh_name: str | None = None):
        self.position_x = Decimal(str(x))
        self.position_y = Decimal(str(y))
        self.position_z = Decimal(str(z))
        if mesh_name is not None:
            self.mesh_name = mesh_name.strip()
        self.save(update_fields=["position_x", "position_y", "position_z", "mesh_name"])
        return self

    def get_books(self):
        return self.books.all().order_by("title")

    def __str__(self) -> str:
        return f"{self.room.name} · Raft {self.shelf_code}"
