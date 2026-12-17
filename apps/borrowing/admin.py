from django.contrib import admin

from .models import BorrowingRecord


@admin.register(BorrowingRecord)
class BorrowingRecordAdmin(admin.ModelAdmin):
    list_display = ("book", "user", "status", "borrow_date", "return_date")
    list_filter = ("status",)
    search_fields = ("book__title", "user__username", "user__email")
    readonly_fields = ("id", "borrow_date")
