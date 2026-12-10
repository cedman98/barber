"""Admin for Clients and their Client Notes (clients spec, sections 1, 6 and 7)."""

from django import forms
from django.contrib import admin
from django.utils.functional import cached_property

from barber.tenancy.admin import ShopScopedAdmin

from .models import Client, ClientNote


class ClientNoteFormSet(forms.BaseInlineFormSet):
    @cached_property
    def empty_form(self):
        # Built while the request's Shop is current (it reads the scoped manager), then kept.
        return super().empty_form


class ClientNoteInline(admin.TabularInline):
    model = ClientNote
    formset = ClientNoteFormSet
    fields = ("text",)
    extra = 0


@admin.register(Client)
class ClientAdmin(ShopScopedAdmin):
    list_display = ("name", "phone", "email", "channel", "language")
    search_fields = ("name", "phone")
    fields = ("name", "phone", "email", "channel", "language")
    inlines = [ClientNoteInline]
