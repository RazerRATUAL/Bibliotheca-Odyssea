from django.contrib import admin

from .models import Room, Shelf


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "excel_sheet_name", "display_order", "model_3d_url")
    search_fields = ("name", "slug", "excel_sheet_name")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Shelf)
class ShelfAdmin(admin.ModelAdmin):
    list_display = ("shelf_code", "room", "position_x", "position_y", "position_z", "mesh_name")
    list_filter = ("room",)
    search_fields = ("shelf_code", "mesh_name", "room__name")
