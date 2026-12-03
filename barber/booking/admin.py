"""Admin for the booking models: Rota patterns, Closures, Absences and the read-only Appointments.

Barbers (and their Service terms) are registered in ``barber.shops.admin`` next to the other
models of that app; they use ``AffectedAppointmentsWarningMixin`` from here.
"""

from zoneinfo import ZoneInfo

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext

from barber.tenancy.admin import ShopScopedAdmin

from .availability import affected_appointments
from .models import Absence, Appointment, Closure, RotaInterval, RotaPattern


class AffectedAppointmentsWarningMixin:
    """After a save that can make Appointments stop fitting, warn with how many there are."""

    def save_related(self, request, form, formsets, change):
        # Runs after the object and its inline rows are saved, and only for valid forms.
        super().save_related(request, form, formsets, change)
        count = len(affected_appointments(now=timezone.now()))
        if count:
            messages.warning(
                request,
                format_html(
                    ngettext(
                        "{count} Appointment no longer fits the Rota, Opening Hours, Closures "
                        'or Absences. <a href="{url}">Please check it.</a>',
                        "{count} Appointments no longer fit the Rota, Opening Hours, Closures "
                        'or Absences. <a href="{url}">Please check them.</a>',
                        count,
                    ),
                    count=count,
                    url=reverse("admin:booking_appointment_changelist"),
                ),
            )


class RotaIntervalFormSet(forms.BaseInlineFormSet):
    @cached_property
    def empty_form(self):
        # Built while the request's Shop is current (it reads the scoped manager), then kept.
        return super().empty_form

    def clean(self):
        super().clean()
        # Intervals that are not saved yet cannot see each other in RotaInterval.clean(), so
        # compare the whole set here.
        by_weekday = {}
        for form in self.forms:
            data = getattr(form, "cleaned_data", None)
            if not data or data.get("DELETE"):
                continue
            weekday, start, end = data.get("weekday"), data.get("start"), data.get("end")
            if weekday is None or start is None or end is None:
                continue
            by_weekday.setdefault(weekday, []).append((start, end))
        for spans in by_weekday.values():
            spans.sort()
            for (_s1, end1), (start2, _e2) in zip(spans, spans[1:], strict=False):
                if start2 < end1:
                    raise ValidationError(
                        _("This Rota interval overlaps another one on the same weekday.")
                    )


class RotaIntervalInline(admin.TabularInline):
    model = RotaInterval
    formset = RotaIntervalFormSet
    fields = ("weekday", "start", "end")
    extra = 0


@admin.register(RotaPattern)
class RotaPatternAdmin(AffectedAppointmentsWarningMixin, ShopScopedAdmin):
    list_display = ("barber", "starts_on")
    fields = ("barber", "starts_on")
    inlines = [RotaIntervalInline]


@admin.register(Closure)
class ClosureAdmin(AffectedAppointmentsWarningMixin, ShopScopedAdmin):
    list_display = ("starts_at", "ends_at")


@admin.register(Absence)
class AbsenceAdmin(AffectedAppointmentsWarningMixin, ShopScopedAdmin):
    list_display = ("barber", "starts_at", "ends_at")


@admin.register(Appointment)
class AppointmentAdmin(ShopScopedAdmin):
    """Read-only: Appointments are made and changed in the booking screens, not here."""

    list_display = ("starts", "ends", "barber", "service", "status", "source", "price")
    fields = ("barber", "service", "starts", "ends", "status", "source", "price")
    readonly_fields = ("starts", "ends")
    list_select_related = ("barber", "service", "shop")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @staticmethod
    def _in_shop_zone(obj, moment):
        local = moment.astimezone(ZoneInfo(obj.shop.time_zone))
        return f"{local:%Y-%m-%d %H:%M}"

    @admin.display(description=_("starts at"), ordering="starts_at")
    def starts(self, obj):
        return self._in_shop_zone(obj, obj.starts_at)

    @admin.display(description=_("ends at"), ordering="ends_at")
    def ends(self, obj):
        return self._in_shop_zone(obj, obj.ends_at)
