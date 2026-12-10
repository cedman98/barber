from django import forms
from django.contrib import admin
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils.functional import cached_property
from django.utils.translation import gettext_lazy as _
from modeltranslation.admin import TranslationAdmin

from barber.booking.admin import AffectedAppointmentsWarningMixin
from barber.counter.models import CounterLogin
from barber.tenancy.admin import ShopScopedAdmin
from barber.tenancy.context import shop_context
from barber.tenancy.middleware import normalise_domain

from .models import Barber, BarberServiceOverride, OpeningHours, Service, Shop, ShopDomain


class ShopDomainFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        primaries = 0
        seen = set()
        for form in self.forms:
            data = getattr(form, "cleaned_data", None)
            if not data or data.get("DELETE"):
                continue
            if data.get("is_primary"):
                primaries += 1
            domain = data.get("domain")
            if domain:
                domain = normalise_domain(domain)
                if domain in seen:
                    raise ValidationError(_("The same domain is listed more than once."))
                seen.add(domain)
        if primaries > 1:
            raise ValidationError(_("A Shop can have only one primary domain."))

    def save(self, commit=True):
        # Rows are saved in form order, and "one primary per Shop" is a partial unique index,
        # which Postgres can't defer. So clear the flag on every row that is losing it (or being
        # deleted) first; otherwise moving the primary to an earlier row would clash. The admin
        # wraps the whole save in one transaction.
        if commit:
            losing = [
                form.instance.pk
                for form in self.initial_forms
                if form.instance.pk
                and form.initial.get("is_primary")
                and (form in self.deleted_forms or not form.cleaned_data.get("is_primary"))
            ]
            if losing:
                ShopDomain.objects.filter(pk__in=losing).update(is_primary=False)
        return super().save(commit)


class ShopDomainInline(admin.TabularInline):
    model = ShopDomain
    formset = ShopDomainFormSet
    extra = 0


MIN_COUNTER_PASSWORD_LENGTH = 10


class ShopAdminForm(forms.ModelForm):
    # Left out of a submitted form, the plan stays as it is (a new Shop starts on the Site Plan).
    plan = forms.ChoiceField(label=_("plan"), choices=Shop.Plan.choices, required=False)
    # An address typed without a scheme ("example.de/datenschutz") is read as https.
    privacy_url = forms.URLField(
        label=Shop._meta.get_field("privacy_url").verbose_name,
        help_text=Shop._meta.get_field("privacy_url").help_text,
        required=False,
        assume_scheme="https",
    )

    # Never shown, never filled in: only a new password can be typed here (stored as a hash).
    counter_password = forms.CharField(
        label=_("Counter Login password"),
        required=False,
        strip=False,
        widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "new-password"}),
        help_text=_("The shared password of the Counter Screen. Leave empty to keep it as it is."),
    )

    class Meta:
        model = Shop
        fields = ["plan"]  # the admin's fieldsets decide the rest

    def clean_plan(self):
        return self.cleaned_data["plan"] or self.instance.plan

    def clean_counter_password(self):
        raw = self.cleaned_data["counter_password"]
        if not raw:
            return raw
        if len(raw) < MIN_COUNTER_PASSWORD_LENGTH:
            raise ValidationError(
                _("The Counter Login password needs at least %(min)d characters."),
                code="password_too_short",
                params={"min": MIN_COUNTER_PASSWORD_LENGTH},
            )
        validate_password(raw)  # too common, only digits, too like the Shop's name and so on
        return raw


@admin.register(Shop)
class ShopAdmin(admin.ModelAdmin):
    form = ShopAdminForm
    list_display = ("name", "slug", "design", "plan")
    list_filter = ("plan",)
    fieldsets = (
        (None, {"fields": ("name", "slug", "design", "plan")}),
        (_("Contact"), {"fields": ("phone", "address", "privacy_url")}),
        (
            _("Booking settings"),
            {
                "fields": (
                    "time_zone",
                    "slot_grid_minutes",
                    "buffer_minutes",
                    "minimum_notice_minutes",
                    "booking_horizon_days",
                    "cancellation_cutoff_hours",
                    "reminders_enabled",
                )
            },
        ),
        (_("Counter Screen"), {"fields": ("counter_password",)}),
    )
    search_fields = ("name", "slug")
    inlines = [ShopDomainInline]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        raw = form.cleaned_data.get("counter_password")
        if raw:
            with shop_context(obj):
                counter_login = CounterLogin.objects.first() or CounterLogin()
                counter_login.set_password(raw)
                counter_login.save()

    def has_delete_permission(self, request, obj=None):
        # Offboarding a Shop is a deliberate process (ADR-0008), not a button.
        return False


@admin.register(Service)
class ServiceAdmin(ShopScopedAdmin, TranslationAdmin):
    list_display = ("name", "default_price", "default_duration_minutes")


@admin.register(OpeningHours)
class OpeningHoursAdmin(ShopScopedAdmin):
    list_display = ("weekday", "opens", "closes")


class BarberServiceOverrideFormSet(forms.BaseInlineFormSet):
    @cached_property
    def empty_form(self):
        # Built while the request's Shop is current (it reads the scoped manager), then kept.
        return super().empty_form


class BarberServiceOverrideInline(admin.TabularInline):
    model = BarberServiceOverride
    formset = BarberServiceOverrideFormSet
    fields = ("service", "offered", "price", "duration_minutes")
    extra = 0


@admin.register(Barber)
class BarberAdmin(AffectedAppointmentsWarningMixin, ShopScopedAdmin):
    list_display = ("name", "display_order", "leaving_date")
    fields = ("name", "display_order", "leaving_date")
    inlines = [BarberServiceOverrideInline]

    def has_delete_permission(self, request, obj=None):
        # A Barber is retired with a leaving date, never deleted.
        return False
