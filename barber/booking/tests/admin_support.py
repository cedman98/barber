"""Helpers for the admin tests: inline formset POST data, a ready-made Shop with one Appointment,
and a way to read the warning messages an admin save produced.

Nothing here knows how the admin is built; it only builds the data a browser would POST. Rows of an
inline are posted under the related name of the foreign key (``service_overrides`` for a Barber's
Service terms, ``intervals`` for a Rota pattern's intervals).
"""

import datetime
from dataclasses import dataclass

from django.contrib.messages import get_messages

from barber.booking.tests.factories import make_appointment, make_barber, make_rota
from barber.booking.tests.helpers import local
from barber.shops.tests.factories import OpeningHoursFactory, ServiceFactory

OVERRIDES = "service_overrides"
INTERVALS = "intervals"


# --- Inline formsets -----------------------------------------------------------------------------


def formset(prefix, rows=(), initial=0):
    """POST data for an inline. ``rows`` are dicts of field values; the first ``initial`` rows are
    existing rows (they carry an ``id``), the rest are new."""
    rows = list(rows)
    data = {
        f"{prefix}-TOTAL_FORMS": str(len(rows)),
        f"{prefix}-INITIAL_FORMS": str(initial),
        f"{prefix}-MIN_NUM_FORMS": "0",
        f"{prefix}-MAX_NUM_FORMS": "1000",
    }
    for index, row in enumerate(rows):
        for name, value in row.items():
            data[f"{prefix}-{index}-{name}"] = str(value)
    return data


def no_overrides():
    return formset(OVERRIDES)


def no_intervals():
    return formset(INTERVALS)


def new_override_row(service, *, offered=True, price="", duration=""):
    row = {"service": service.pk, "price": price, "duration_minutes": duration}
    if offered:
        row["offered"] = "on"
    return row


def existing_override_row(override, *, offered=True, price="", duration=""):
    return {"id": override.pk, "barber": override.barber_id} | new_override_row(
        override.service, offered=offered, price=price, duration=duration
    )


def new_interval_row(weekday, start, end):
    return {"weekday": weekday, "start": start, "end": end}


def existing_interval_row(interval, *, weekday=None, start=None, end=None, delete=False):
    row = {
        "id": interval.pk,
        "pattern": interval.pattern_id,
        "weekday": interval.weekday if weekday is None else weekday,
        "start": start or f"{interval.start:%H:%M}",
        "end": end or f"{interval.end:%H:%M}",
    }
    if delete:
        row["DELETE"] = "on"
    return row


# --- Plain forms ---------------------------------------------------------------------------------


def barber_form(name="Ali", display_order=1, leaving_date="", overrides=None):
    return {"name": name, "display_order": display_order, "leaving_date": leaving_date} | (
        no_overrides() if overrides is None else overrides
    )


def rota_pattern_form(barber, starts_on, intervals=None):
    return {"barber": barber.pk, "starts_on": starts_on} | (
        no_intervals() if intervals is None else intervals
    )


def period_form(start_day, end_day, start_time="00:00:00", end_time="00:00:00", **extra):
    """Closure and Absence share the same two date-time fields (split date and time widgets)."""
    return {
        "starts_at_0": str(start_day),
        "starts_at_1": start_time,
        "ends_at_0": str(end_day),
        "ends_at_1": end_time,
    } | extra


# --- A Shop with a Rota and one Appointment that fits it ----------------------------------------


def future_monday(days_ahead=14):
    """A Monday at least ``days_ahead`` days from now, so the Appointment is always in the future
    whatever day the tests run on."""
    today = datetime.datetime.now(datetime.UTC).date()
    day = today + datetime.timedelta(days=days_ahead)
    return day + datetime.timedelta(days=(0 - day.weekday()) % 7)


@dataclass
class RotaWorld:
    shop: object
    barber: object
    service: object
    monday: datetime.date
    appointment: object

    def on(self, clock, days=0):
        """A Berlin wall-clock moment on the Monday of the Appointment (plus ``days``)."""
        return local(self.monday + datetime.timedelta(days=days), clock)


def make_rota_world(shop, barber_name="Ali"):
    """Opening Hours Monday to Saturday 09:00-19:00 and one Barber who works exactly then, under a
    Rota pattern that began long ago. One Booked 30-minute Appointment at 10:00 on a future Monday
    fits all of it, so nothing is affected until a test changes something."""
    for weekday in range(6):
        OpeningHoursFactory(
            shop=shop,
            weekday=weekday,
            opens=datetime.time(9, 0),
            closes=datetime.time(19, 0),
        )
    barber = make_barber(shop, barber_name, 1)
    make_rota(
        barber,
        {weekday: [("09:00", "19:00")] for weekday in range(6)},
        starts_on=datetime.date(2020, 1, 1),
    )
    service = ServiceFactory(shop=shop, default_duration_minutes=30)
    monday = future_monday()
    appointment = make_appointment(barber, service, local(monday, "10:00"))
    return RotaWorld(shop, barber, service, monday, appointment)


# --- Reading the messages of a response ---------------------------------------------------------


def warning_messages(response):
    """The warning messages queued by the request, as plain strings."""
    return [str(m) for m in get_messages(response.wsgi_request) if m.level_tag == "warning"]
