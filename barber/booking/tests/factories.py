"""Builders for the booking tests, including the spec's fixture Shop (section 10).

These are plain functions rather than factory_boy classes, because the models they create do
not exist when pytest collects the tests. Models are imported lazily through ``helpers``.
Every Shop-owned row is created inside ``shop_context(shop)``, as the factories in
``barber/shops/tests/factories.py`` do.
"""

import datetime
from dataclasses import dataclass
from decimal import Decimal

from barber.booking.tests.helpers import booking, shops, t
from barber.shops.tests.factories import OpeningHoursFactory, ServiceFactory, ShopFactory
from barber.tenancy.context import shop_context

# Weekly Rota patterns from the spec: weekday (0 = Monday) -> list of (start, end).
ALI_WEEK = {day: [("10:00", "14:00"), ("15:00", "19:00")] for day in range(5)}
BEN_WEEK = {day: [("09:00", "17:00")] for day in range(6)}

DEFAULT_PATTERN_START = datetime.date(2027, 1, 1)


def make_barber(shop, name, display_order, *, leaving_date=None):
    with shop_context(shop):
        return shops.Barber.objects.create(
            name=name, display_order=display_order, leaving_date=leaving_date
        )


def make_override(barber, service, *, offered=True, price=None, duration_minutes=None):
    """A Barber's own terms for one Service. ``None`` means "use the Service's default"."""
    with shop_context(barber.shop):
        return shops.BarberServiceOverride.objects.create(
            barber=barber,
            service=service,
            offered=offered,
            price=None if price is None else Decimal(price),
            duration_minutes=duration_minutes,
        )


def make_rota(barber, week, starts_on=DEFAULT_PATTERN_START):
    """A weekly pattern for the Barber, valid from ``starts_on``. Returns the RotaPattern.

    ``week`` maps weekday -> list of ("HH:MM", "HH:MM"). Saved without ``full_clean``, so tests
    may build patterns that the validation would refuse.
    """
    with shop_context(barber.shop):
        pattern = booking.RotaPattern.objects.create(barber=barber, starts_on=starts_on)
        for weekday, intervals in week.items():
            for start, end in intervals:
                booking.RotaInterval.objects.create(
                    pattern=pattern, weekday=weekday, start=t(start), end=t(end)
                )
    return pattern


def make_closure(shop, starts_at, ends_at):
    with shop_context(shop):
        return booking.Closure.objects.create(starts_at=starts_at, ends_at=ends_at)


def make_absence(barber, starts_at, ends_at):
    with shop_context(barber.shop):
        return booking.Absence.objects.create(barber=barber, starts_at=starts_at, ends_at=ends_at)


def make_appointment(
    barber,
    service,
    starts_at,
    *,
    duration=None,
    price=None,
    status="BOOKED",
    source="ONLINE",
    note="",
):
    """An Appointment saved directly, with no rule checks.

    Duration and price default to the Service's defaults (not the Barber's override), so pass
    them when a test needs the Barber's own values. ``status`` and ``source`` are enum names.
    """
    duration = service.default_duration_minutes if duration is None else duration
    price = service.default_price if price is None else price
    with shop_context(barber.shop):
        return booking.Appointment.objects.create(
            barber=barber,
            service=service,
            starts_at=starts_at,
            ends_at=starts_at + datetime.timedelta(minutes=duration),
            duration_minutes=duration,
            price=price,
            status=booking.Appointment.Status[status],
            source=booking.Appointment.Source[source],
            note=note,
        )


@dataclass
class World:
    """The spec's fixture Shop (section 10) with its Barbers, Services and Rota patterns."""

    shop: object
    ali: object
    ben: object
    skin_fade: object
    beard_trim: object
    colour: object
    ali_pattern: object
    ben_pattern: object

    def configure(self, **settings):
        """Change Shop settings, for example ``buffer_minutes=5``."""
        for name, value in settings.items():
            setattr(self.shop, name, value)
        self.shop.save()

    def set_leaving_date(self, barber, day):
        barber.leaving_date = day
        with shop_context(self.shop):
            barber.save()


def make_fixture_shop(name="Kiezschnitt Fixture", slug="fixture-shop", **shop_settings):
    """Time zone Europe/Berlin, grid 15, buffer 0, Minimum Notice 60, Horizon 42, Cutoff 24 h
    (the Shop defaults), plus the Opening Hours, Barbers and Services of spec section 10."""
    shop = ShopFactory(name=name, slug=slug, **shop_settings)
    for weekday in range(6):  # Monday to Saturday; Sunday is closed
        OpeningHoursFactory(shop=shop, weekday=weekday, opens=t("09:00"), closes=t("19:00"))

    ali = make_barber(shop, "Ali", 1)
    ben = make_barber(shop, "Ben", 2)
    ali_pattern = make_rota(ali, ALI_WEEK)
    ben_pattern = make_rota(ben, BEN_WEEK)

    skin_fade = ServiceFactory(
        shop=shop,
        name_en="Skin fade",
        name_de="Skin Fade",
        default_price=Decimal("25.00"),
        default_duration_minutes=30,
    )
    make_override(ben, skin_fade, price="30.00", duration_minutes=45)

    beard_trim = ServiceFactory(
        shop=shop,
        name_en="Beard trim",
        name_de="Bartpflege",
        default_price=Decimal("12.00"),
        default_duration_minutes=15,
    )
    make_override(ali, beard_trim, offered=False)

    colour = ServiceFactory(
        shop=shop,
        name_en="Colour",
        name_de="Farbe",
        default_price=Decimal("60.00"),
        default_duration_minutes=90,
        staff_entry_only=True,
    )

    return World(shop, ali, ben, skin_fade, beard_trim, colour, ali_pattern, ben_pattern)


@dataclass
class DstShop:
    """The daylight-saving fixture (examples 26 and 27): Opening Hours Sunday 00:00-06:00, Rota
    Sunday 01:00-04:00, grid 30 minutes, one 60-minute Service."""

    shop: object
    barber: object
    service: object
    long_service: object
    medium_service: object


def make_dst_shop(slug="dst-shop"):
    shop = ShopFactory(name="Nachtschnitt", slug=slug, slot_grid_minutes=30)
    OpeningHoursFactory(shop=shop, weekday=6, opens=t("00:00"), closes=t("06:00"))
    barber = make_barber(shop, "Dilan", 1)
    make_rota(barber, {6: [("01:00", "04:00")]})

    def service(name, minutes):
        return ServiceFactory(
            shop=shop,
            name_en=name,
            name_de=name,
            default_price=Decimal("40.00"),
            default_duration_minutes=minutes,
        )

    return DstShop(
        shop, barber, service("One hour", 60), service("Four hours", 240), service("Two hours", 120)
    )
