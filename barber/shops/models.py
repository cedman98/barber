from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from barber.tenancy.context import get_current_shop, shop_context
from barber.tenancy.middleware import normalise_domain
from barber.tenancy.models import ShopOwnedModel


class Shop(models.Model):
    """A barbershop that is a tenant of the platform. Platform data, not Shop-owned."""

    name = models.CharField(_("name"), max_length=200)
    slug = models.SlugField(_("slug"), unique=True)
    design = models.SlugField(
        _("design"),
        default="placeholder",
        help_text=_("Which Site template folder renders this Shop."),
    )

    class Plan(models.TextChoices):
        SITE = "site", _("Site Plan")
        BOOKING = "booking", _("Booking Plan")

    plan = models.CharField(_("plan"), max_length=20, choices=Plan.choices, default=Plan.SITE)
    # Contact details shown to Clients on the booking pages (docs/specs/online-booking.md).
    phone = models.CharField(_("phone"), max_length=40, blank=True)
    address = models.CharField(_("address"), max_length=300, blank=True)
    privacy_url = models.URLField(
        _("privacy page (Datenschutz) URL"),
        blank=True,
        help_text=_("The booking pages link to it."),
    )
    # Booking settings (docs/specs/availability.md, section 2).
    time_zone = models.CharField(_("time zone"), max_length=64, default="Europe/Berlin")
    slot_grid_minutes = models.PositiveSmallIntegerField(
        _("start-time grid (minutes)"),
        default=15,
        validators=[MinValueValidator(1)],
        help_text=_("Online start times fall on multiples of this. It must divide 60."),
    )
    buffer_minutes = models.PositiveSmallIntegerField(
        _("buffer (minutes)"),
        default=0,
        help_text=_("Minutes kept free between a Barber's Appointments when Clients book online."),
    )
    minimum_notice_minutes = models.PositiveIntegerField(_("minimum notice (minutes)"), default=60)
    booking_horizon_days = models.PositiveSmallIntegerField(_("booking horizon (days)"), default=42)
    cancellation_cutoff_hours = models.PositiveSmallIntegerField(
        _("cancellation cutoff (hours)"), default=24
    )
    reminders_enabled = models.BooleanField(
        _("send Reminders"),
        default=True,
        help_text=_("Clients are reminded 24 hours before their Appointment."),
    )

    class Meta:
        verbose_name = _("Shop")
        verbose_name_plural = _("Shops")
        constraints = [
            models.CheckConstraint(
                condition=Q(slot_grid_minutes__in=[m for m in range(1, 61) if 60 % m == 0]),
                name="shops_shop_slot_grid_divides_60",
                violation_error_message=_("The start-time grid must divide 60 minutes evenly."),
            )
        ]

    def __str__(self):
        return self.name

    @property
    def on_booking_plan(self):
        return self.plan == self.Plan.BOOKING

    def clean(self):
        super().clean()
        if self.slot_grid_minutes and 60 % self.slot_grid_minutes != 0:
            raise ValidationError(
                {"slot_grid_minutes": _("The start-time grid must divide 60 minutes evenly.")}
            )
        try:
            ZoneInfo(self.time_zone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValidationError({"time_zone": _("This is not a known time zone.")}) from None


class ShopDomain(models.Model):
    """A domain that routes to a Shop. Read by the middleware before any current Shop exists."""

    shop = models.ForeignKey(
        Shop, on_delete=models.CASCADE, related_name="domains", verbose_name=_("Shop")
    )
    domain = models.CharField(_("domain"), max_length=253, unique=True)
    is_primary = models.BooleanField(_("primary domain"), default=False)

    class Meta:
        verbose_name = _("Shop domain")
        verbose_name_plural = _("Shop domains")
        constraints = [
            models.UniqueConstraint(
                fields=["shop"],
                condition=Q(is_primary=True),
                name="shops_one_primary_domain_per_shop",
            )
        ]

    def __str__(self):
        return self.domain

    def save(self, *args, **kwargs):
        self.domain = normalise_domain(self.domain)
        if self.domain == normalise_domain(settings.PLATFORM_DOMAIN):
            # The middleware would serve the platform (admin) on it, not the Shop.
            raise ValueError("A ShopDomain cannot be the platform domain.")
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        self.domain = normalise_domain(self.domain)
        if self.domain == normalise_domain(settings.PLATFORM_DOMAIN):
            raise ValidationError(
                {"domain": _("This is the platform's own domain and cannot belong to a Shop.")}
            )


class OpeningHours(ShopOwnedModel):
    class Weekday(models.IntegerChoices):
        MONDAY = 0, _("Monday")
        TUESDAY = 1, _("Tuesday")
        WEDNESDAY = 2, _("Wednesday")
        THURSDAY = 3, _("Thursday")
        FRIDAY = 4, _("Friday")
        SATURDAY = 5, _("Saturday")
        SUNDAY = 6, _("Sunday")

    weekday = models.IntegerField(_("weekday"), choices=Weekday.choices)
    opens = models.TimeField(_("opens"))
    closes = models.TimeField(_("closes"))

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Opening Hours")
        verbose_name_plural = _("Opening Hours")
        ordering = ["weekday", "opens"]
        constraints = [
            models.CheckConstraint(
                condition=Q(closes__gt=F("opens")), name="shops_openinghours_closes_after_opens"
            )
        ]

    def clean(self):
        super().clean()
        if self.weekday is None or self.opens is None or self.closes is None:
            return
        shop = self.shop if self.shop_id is not None else get_current_shop()
        if shop is None:
            return
        # Touching intervals are allowed, so the comparisons are strict.
        with shop_context(shop):
            overlapping = OpeningHours.objects.filter(
                weekday=self.weekday, opens__lt=self.closes, closes__gt=self.opens
            ).exclude(pk=self.pk)
            if overlapping.exists():
                raise ValidationError(
                    _("These Opening Hours overlap other Opening Hours on the same weekday.")
                )

    def __str__(self):
        return f"{self.get_weekday_display()} {self.opens:%H:%M}-{self.closes:%H:%M}"


class Service(ShopOwnedModel):
    name = models.CharField(_("name"), max_length=200)
    description = models.TextField(_("description"), blank=True)
    default_price = models.DecimalField(
        _("default price (EUR)"),
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    default_duration_minutes = models.PositiveSmallIntegerField(
        _("default duration (minutes)"), validators=[MinValueValidator(1)]
    )
    staff_entry_only = models.BooleanField(
        _("staff entry only"),
        default=False,
        help_text=_("Clients cannot book this Service online. It still appears on the Site."),
    )

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Service")
        verbose_name_plural = _("Services")
        constraints = [
            models.CheckConstraint(
                condition=Q(default_price__gte=0), name="shops_service_price_not_negative"
            ),
            models.CheckConstraint(
                condition=Q(default_duration_minutes__gte=1),
                name="shops_service_duration_positive",
            ),
        ]

    def __str__(self):
        return self.name


class Barber(ShopOwnedModel):
    name = models.CharField(_("name"), max_length=200)
    display_order = models.PositiveSmallIntegerField(
        _("display order"),
        default=0,
        help_text=_("Barbers are listed lowest first. It also settles ties when assigning."),
    )
    leaving_date = models.DateField(
        _("leaving date"),
        null=True,
        blank=True,
        help_text=_("From this date on, the Barber has no Rota and no Slots."),
    )

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Barber")
        verbose_name_plural = _("Barbers")
        ordering = ["display_order", "pk"]

    def __str__(self):
        return self.name


class BarberServiceOverride(ShopOwnedModel):
    """A Barber's own terms for one Service. An empty price or duration means "use the default"."""

    barber = models.ForeignKey(
        Barber,
        on_delete=models.CASCADE,
        related_name="service_overrides",
        verbose_name=_("Barber"),
    )
    service = models.ForeignKey(
        Service,
        on_delete=models.CASCADE,
        related_name="barber_overrides",
        verbose_name=_("Service"),
    )
    offered = models.BooleanField(_("offered"), default=True)
    price = models.DecimalField(
        _("price (EUR)"),
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    duration_minutes = models.PositiveSmallIntegerField(
        _("duration (minutes)"), null=True, blank=True, validators=[MinValueValidator(1)]
    )

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Barber's Service terms")
        verbose_name_plural = _("Barbers' Service terms")
        constraints = [
            models.UniqueConstraint(
                fields=["barber", "service"], name="shops_override_one_per_barber_and_service"
            ),
            models.CheckConstraint(
                condition=Q(price__isnull=True) | Q(price__gte=0),
                name="shops_override_price_not_negative",
            ),
            models.CheckConstraint(
                condition=Q(duration_minutes__isnull=True) | Q(duration_minutes__gte=1),
                name="shops_override_duration_positive",
            ),
        ]

    def __str__(self):
        return f"{self.barber} / {self.service}"
