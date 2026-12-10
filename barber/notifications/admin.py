"""Admin for Messages: a read-only record of what was sent to Clients."""

from django.contrib import admin

from barber.tenancy.admin import ShopScopedAdmin

from .models import Message


@admin.register(Message)
class MessageAdmin(ShopScopedAdmin):
    list_display = ("created_at", "kind", "channel", "to", "status", "attempts")
    list_filter = ("kind", "status")
    ordering = ("-created_at", "-pk")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
