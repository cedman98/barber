"""Helpers for the online booking page tests.

Form field names are not fixed by the spec; these tests use: ``name``, ``phone``, ``email``,
``channel`` (``sms`` or ``email``), ``note`` for the details form, ``code`` for the code form and
``start`` (the ISO UTC time) for the reschedule form.

Calendar: now is Monday 2027-03-01 08:00 Berlin. Appointments are on Monday 2027-03-08. Daylight
saving time starts on Sunday 2027-03-28, so Monday 2027-03-29 is on summer time.
"""

import re
from urllib.parse import unquote, urlencode

from django.urls import reverse
from django.utils import translation

from barber.booking.tests.helpers import (  # noqa: F401
    BERLIN,
    MON,
    NOW,
    TUE,
    UTC,
    at,
    booking,
    local,
)
from barber.clients.tests.support import (  # noqa: F401 - re-exported for the tests
    PHONE,
    PHONE_LOCAL,
    attach,
    code_in,
    link_tokens,
    make_client,
    messages,
    raw_of,
)

A_HOST = "kiezschnitt.localhost"
B_HOST = "fadenlicht.localhost"
SHOP_URLCONF = "config.urls_shop"


def url(name, *args, lang="de", **query):
    """A path of the Shop Sites (German at the root, English under /en/)."""
    with translation.override(lang):
        path = reverse(name, args=args, urlconf=SHOP_URLCONF)
    query = {key: value for key, value in query.items() if value is not None}
    return f"{path}?{urlencode(query)}" if query else path


def iso(moment):
    """The start time as the booking URLs carry it: ISO 8601, UTC."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def get(client, path, host=A_HOST, ip="10.0.0.1"):
    return client.get(path, HTTP_HOST=host, REMOTE_ADDR=ip)


def post(client, path, data=None, host=A_HOST, ip="10.0.0.1"):
    return client.post(path, data or {}, HTTP_HOST=host, REMOTE_ADDR=ip)


def details_url(world, *, service=None, barber="ali", start=None, lang="de"):
    """The details step for Ali's (default) Skin fade at 10:00 on Monday 2027-03-08."""
    service = service or world.skin_fade
    barber = {"ali": world.ali, "ben": world.ben}.get(barber, barber)
    barber_value = barber if isinstance(barber, str) else barber.pk
    start = start or at("10:00")
    return url(
        "booking:details", lang=lang, service=service.pk, barber=barber_value, start=iso(start)
    )


def details_form(**overrides):
    data = {
        "name": "Kai Kruse",
        "phone": PHONE_LOCAL,
        "email": "",
        "channel": "sms",
        "note": "",
    }
    return data | overrides


def start_booking(client, world, committed, *, lang="de", ip="10.0.0.1", host=A_HOST, **form):
    """Step 5: send the details form for the default Slot. Returns the response."""
    path = details_url(world, lang=lang, **{k: form.pop(k) for k in list(form) if k in KEYS})
    with committed():
        return post(client, path, details_form(**form), host=host, ip=ip)


KEYS = {"service", "barber", "start"}


def appointments(world):
    return list(booking.Appointment.objects.order_by("pk"))


def verification_messages(world):
    return messages(world.shop, "VERIFICATION")


def latest_code(world):
    return code_in(verification_messages(world)[-1])


def other_code(code):
    return "000000" if code != "000000" else "111111"


def book_by_sms(client, world, committed, *, lang="de", **form):
    """Steps 5 to 7 with an SMS code. Returns (details response, verify response)."""
    first = start_booking(client, world, committed, lang=lang, **form)
    assert first.status_code == 302, first.content.decode()
    with committed():
        second = post(client, url("booking:verify", lang=lang), {"code": latest_code(world)})
    return first, second


def verified_device_cookie(world, **client_fields):
    """A Client of Shop A with a Verified Device; returns (client, raw cookie value)."""
    from barber.clients import verification

    client = make_client(world.shop, **client_fields)
    return client, verification.remember_device(client, now=NOW)


def text(response):
    return response.content.decode()


def starts_in(content):
    """The ``start=`` values of every link or form on a page, decoded."""
    return [unquote(found) for found in re.findall(r"start=([^\"'&\s<>]+)", content)]
