from django.contrib import admin

from .models import Book


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ("title", "author", "shelf", "status", "volume_details", "legacy_loan_note")
    list_filter = ("status", "shelf__room", "category")
    search_fields = ("title", "author", "isbn", "shelf__shelf_code", "legacy_loan_note")
    autocomplete_fields = ("shelf",)
