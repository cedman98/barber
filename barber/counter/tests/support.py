"""Helpers for the Counter Screen page tests.

The spec fixes the URL names (namespace ``counter``) but not the form field names. These tests use:

- login: ``password``
- Staff Entry: ``service``, ``barber`` (pks), ``date`` (YYYY-MM-DD), ``time`` (HH:MM, Shop time),
  ``client`` (an existing Client's pk), ``name`` + ``phone`` (a new Client), ``note``, ``confirm``
  (``1`` to save despite the warnings). Rescheduling uses ``date``, ``time`` and ``confirm``.
- outcomes: ``outcome`` is the Appointment status value: ``completed``, ``no_show`` or ``booked``.
- Walk-ins: add with ``name``, ``barber``, ``service``; ``action`` is one of start,
  start_squeeze_in, complete, leave, undo, up, down; change the Barber with ``barber``.
- Client pages: search with ``q``; edit with ``name`` and ``email``; Client Notes use ``text``.
- ``note_add`` and ``client_edit`` take the Client's pk, like ``client``.

Calendar: see ``barber.booking_site.tests.support``. Monday 2027-03-08 is the day most tests use.
"""

import html
import re

from barber.booking.tests.factories import make_appointment  # noqa: F401
from barber.booking_site.tests.support import (  # noqa: F401 - re-exported for the tests
    A_HOST,
    B_HOST,
    BERLIN,
    MON,
    NOW,
    PHONE,
    PHONE_LOCAL,
    TUE,
    UTC,
    at,
    attach,
    booking,
    get,
    local,
    make_client,
    messages,
    post,
    text,
    url,
)
from barber.clients.tests.support import (  # noqa: F401
    all_database_text,
    appointment_of,
    mentions_date,
)
from barber.queue.tests.support import make_walk_in, reload, status  # noqa: F401
from barber.tenancy.context import shop_context

PASSWORD = "correct horse battery staple"
MON_ISO = "2027-03-08"
SECOND_PHONE = "+4917012345678"
THIRD_PHONE = "+4915198765432"


def set_counter_password(shop, raw=PASSWORD):
    """Give the Shop a Counter Login with this password (as an Operator would)."""
    from barber.counter.models import CounterLogin

    with shop_context(shop):
        row = CounterLogin.objects.first() or CounterLogin()
        row.set_password(raw)
        row.save()
        return row


def readable(response):
    """The page as text, with HTML entities decoded (``&#x27;`` becomes an apostrophe)."""
    return html.unescape(text(response))


def is_logged_in(browser, host=A_HOST, ip="10.0.0.1"):
    """Whether the Counter Screen opens for this browser: 200 yes, a redirect to login no."""
    response = get(browser, url("counter:today"), host=host, ip=ip)
    assert response.status_code in (200, 302), response.status_code
    return response.status_code == 200


def wrong_passwords(browser, count, host=A_HOST, ip="10.0.0.1"):
    for attempt in range(count):
        response = post(
            browser, url("counter:login"), {"password": f"wrong-{attempt}"}, host=host, ip=ip
        )
        assert response.status_code != 302


def entry_form(world, **overrides):
    """A Staff Entry for Ali's Skin fade on Monday 2027-03-08 at 10:00, with no Client."""
    data = {
        "service": world.skin_fade.pk,
        "barber": world.ali.pk,
        "date": MON_ISO,
        "time": "10:00",
        "client": "",
        "name": "",
        "phone": "",
        "note": "",
    }
    return data | overrides


def appointments_of(world):
    with shop_context(world.shop):
        return list(booking.Appointment.objects.order_by("pk"))


def fresh(row):
    """The row as saved now (rows are scoped, so look it up inside its Shop)."""
    with shop_context(row.shop):
        return type(row).objects.get(pk=row.pk)


def exists(row):
    with shop_context(row.shop):
        return type(row).objects.filter(pk=row.pk).exists()


def client_count(world):
    from barber.clients.models import Client

    with shop_context(world.shop):
        return Client.objects.count()


def external_resources(content):
    """Every src, href or CSS url() in the page that points to another site."""
    found = re.findall(r"""(?:src|href|action)\s*=\s*["'](\s*(?:https?:)?//[^"']+)["']""", content)
    found += re.findall(r"""url\(\s*["']?\s*(?:https?:)?//[^)"']+""", content)
    found += re.findall(r"""@import\s+["']?\s*(?:https?:)?//[^;"']+""", content)
    return found
