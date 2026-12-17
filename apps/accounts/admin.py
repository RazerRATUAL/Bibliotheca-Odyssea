from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import ActivityLog, UserAccount


@admin.register(UserAccount)
class UserAccountAdmin(UserAdmin):
    list_display = ("username", "email", "role", "account_status", "email_verified", "date_joined")
    list_filter = ("role", "account_status", "email_verified")
    search_fields = ("username", "email", "first_name", "last_name")
    ordering = ("-date_joined",)
    fieldsets = UserAdmin.fieldsets + (
        ("Rol & Stare Bibliotecă", {"fields": ("role", "account_status", "email_verified")}),
    )


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ("timestamp", "user", "action", "details")
    list_filter = ("action",)
    search_fields = ("user__username", "action", "details")
    readonly_fields = ("id", "user", "action", "timestamp", "details")
