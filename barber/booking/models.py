from zoneinfo import ZoneInfo

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeBoundary, RangeOperators
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Func, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from barber.clients.models import Client, Language
from barber.shops.models import Barber, OpeningHours, Service
from barber.tenancy.context import get_current_shop, shop_context
from barber.tenancy.models import ShopOwnedModel


class RotaPattern(ShopOwnedModel):
    """A Barber's weekly Rota, in effect from ``starts_on`` until a later pattern starts."""

    barber = models.ForeignKey(
        Barber, on_delete=models.CASCADE, related_name="rota_patterns", verbose_name=_("Barber")
    )
    starts_on = models.DateField(_("starts on"))

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Rota pattern")
        verbose_name_plural = _("Rota patterns")
        ordering = ["barber", "starts_on"]
        constraints = [
            models.UniqueConstraint(
                fields=["barber", "starts_on"], name="booking_one_rota_pattern_per_barber_and_day"
            )
        ]

    def __str__(self):
        return f"{self.barber}, {self.starts_on}"


class RotaInterval(ShopOwnedModel):
    """One stretch of local working time on one weekday. A gap between two intervals is a break."""

    pattern = models.ForeignKey(
        RotaPattern,
        on_delete=models.CASCADE,
        related_name="intervals",
        verbose_name=_("Rota pattern"),
    )
    weekday = models.IntegerField(_("weekday"), choices=OpeningHours.Weekday.choices)
    start = models.TimeField(_("start"))
    end = models.TimeField(_("end"))

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Rota interval")
        verbose_name_plural = _("Rota intervals")
        ordering = ["pattern", "weekday", "start"]
        constraints = [
            models.CheckConstraint(
                condition=Q(end__gt=F("start")), name="booking_rotainterval_end_after_start"
            )
        ]

    def __str__(self):
        return f"{self.get_weekday_display()} {self.start:%H:%M}-{self.end:%H:%M}"

    def clean(self):
        super().clean()
        if self.weekday is None or self.start is None or self.end is None:
            return
        if self.end <= self.start:
            raise ValidationError({"end": _("The end must be after the start.")})
        shop = self.shop if self.shop_id is not None else get_current_shop()
        if shop is None:
            return
        with shop_context(shop):
            inside_one_opening_interval = OpeningHours.objects.filter(
                weekday=self.weekday, opens__lte=self.start, closes__gte=self.end
            ).exists()
            if not inside_one_opening_interval:
                raise ValidationError(
                    _("A Rota interval must lie within one of the Opening Hours of its weekday.")
                )
            overlapping = RotaInterval.objects.filter(
                pattern=self.pattern_id,
                weekday=self.weekday,
                start__lt=self.end,
                end__gt=self.start,
            ).exclude(pk=self.pk)
            if overlapping.exists():
                raise ValidationError(
                    _("This Rota interval overlaps another one on the same weekday.")
                )


class Closure(ShopOwnedModel):
    """The whole Shop is closed from one moment to another. No Barber gets Slots."""

    starts_at = models.DateTimeField(_("starts at"))
    ends_at = models.DateTimeField(_("ends at"))

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Closure")
        verbose_name_plural = _("Closures")
        ordering = ["starts_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")), name="booking_closure_ends_after_start"
            )
        ]

    def __str__(self):
        return f"{self.starts_at:%Y-%m-%d %H:%M} - {self.ends_at:%Y-%m-%d %H:%M}"


class Absence(ShopOwnedModel):
    """One Barber is off from one moment to another, while the Shop stays open."""

    barber = models.ForeignKey(
        Barber, on_delete=models.CASCADE, related_name="absences", verbose_name=_("Barber")
    )
    starts_at = models.DateTimeField(_("starts at"))
    ends_at = models.DateTimeField(_("ends at"))

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Absence")
        verbose_name_plural = _("Absences")
        ordering = ["starts_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")), name="booking_absence_ends_after_start"
            )
        ]

    def __str__(self):
        return f"{self.barber}: {self.starts_at:%Y-%m-%d %H:%M} - {self.ends_at:%Y-%m-%d %H:%M}"


class Appointment(ShopOwnedModel):
    class Status(models.TextChoices):
        BOOKED = "booked", _("Booked")
        COMPLETED = "completed", _("Completed")
        CANCELLED = "cancelled", _("Cancelled")
        NO_SHOW = "no_show", _("No-show")

    class Source(models.TextChoices):
        ONLINE = "online", _("Online")
        STAFF = "staff", _("Staff Entry")

    barber = models.ForeignKey(
        Barber, on_delete=models.PROTECT, related_name="appointments", verbose_name=_("Barber")
    )
    service = models.ForeignKey(
        Service, on_delete=models.PROTECT, related_name="appointments", verbose_name=_("Service")
    )
    starts_at = models.DateTimeField(_("starts at"))
    ends_at = models.DateTimeField(_("ends at"))
    # The Barber's duration and price at the time of booking, so later changes leave it alone.
    duration_minutes = models.PositiveSmallIntegerField(_("duration (minutes)"))
    price = models.DecimalField(_("price (EUR)"), max_digits=8, decimal_places=2)
    status = models.CharField(
        _("status"), max_length=20, choices=Status.choices, default=Status.BOOKED
    )
    source = models.CharField(_("source"), max_length=20, choices=Source.choices)
    note = models.TextField(_("Appointment Note"), blank=True)
    # The Client stays optional (Staff Entries) and is dropped, not the Appointment, when the
    # Client is deleted (clients spec, section 7).
    client = models.ForeignKey(
        Client,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="appointments",
        verbose_name=_("Client"),
    )
    language = models.CharField(
        _("language"), max_length=5, choices=Language.choices, default=Language.DE
    )
    # When it was made or last rescheduled, which decides whether it gets a Reminder (clients
    # spec, section 5).
    booked_at = models.DateTimeField(_("booked at"), default=timezone.now)
    # The start time a Reminder was last made for; a reschedule makes a new Reminder due.
    reminded_for = models.DateTimeField(_("reminded for"), null=True, blank=True, editable=False)
    # When staff recorded the outcome (Completed or No-show). It decides whether the outcome can
    # still be corrected: only on the same local day (counter spec, section 4).
    outcome_at = models.DateTimeField(
        _("outcome recorded at"), null=True, blank=True, editable=False
    )

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Appointment")
        verbose_name_plural = _("Appointments")
        ordering = ["starts_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")), name="booking_appointment_ends_after_start"
            ),
            # A Barber is never double booked: the service times [starts_at, ends_at) of their
            # non-Cancelled Appointments may not overlap. Postgres enforces it, so it holds
            # even when two requests race (needs the btree_gist extension).
            ExclusionConstraint(
                name="booking_appointment_no_double_booking",
                expressions=[
                    ("barber", RangeOperators.EQUAL),
                    (
                        Func(
                            F("starts_at"),
                            F("ends_at"),
                            RangeBoundary(),
                            function="TSTZRANGE",
                            output_field=DateTimeRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
                condition=~Q(status="cancelled"),
            ),
        ]

    def __str__(self):
        # On the Shop's own wall clock, not UTC.
        starts_at = self.starts_at.astimezone(ZoneInfo(self.shop.time_zone))
        return f"{self.barber}: {starts_at:%Y-%m-%d %H:%M}"
