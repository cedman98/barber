"""Helpers for the Clients, Verification and Messages tests.

Nothing here imports the new apps at module level. The proxies below import a module on first
use, so a missing module fails the one test that uses it and never stops collection.

Calendar: now is Monday 2027-03-01 08:00 in Berlin (``NOW``). Appointments are on Monday
2027-03-08 (``MON``), Ali's Skin fade at 10:00 unless a test says otherwise. Daylight-saving time
starts on Sunday 2027-03-28, so Monday 2027-03-29 is already on summer time.
"""

import datetime
import importlib
import re
from urllib.parse import unquote

from barber.booking.tests.factories import make_appointment
from barber.booking.tests.helpers import (  # noqa: F401 - re-exported for the tests
    BERLIN,
    MON,
    NOW,
    UTC,
    at,
    av,
    booking,
    local,
)
from barber.tenancy.context import shop_context


class _LazyModule:
    def __init__(self, path):
        self._path = path

    def __getattr__(self, name):
        return getattr(importlib.import_module(self._path), name)


cl = _LazyModule("barber.clients.models")
phones = _LazyModule("barber.clients.phones")
verification = _LazyModule("barber.clients.verification")
retention = _LazyModule("barber.clients.retention")
manage_links = _LazyModule("barber.clients.manage_links")
nm = _LazyModule("barber.notifications.models")
notifications = _LazyModule("barber.notifications")
on = _LazyModule("barber.notifications.appointments")

MINUTE = datetime.timedelta(minutes=1)
HOUR = datetime.timedelta(hours=1)
DAY = datetime.timedelta(days=1)

PHONE = "+4915112345678"
PHONE_LOCAL = "0151 12345678"  # the same number as PHONE, written the German way


# --- Clients ------------------------------------------------------------------------------------


def make_client(
    shop,
    *,
    name="Kai Kruse",
    phone=PHONE,
    email="",
    channel="SMS",
    language="de",
    created_at=None,
):
    """A Client saved directly. ``shop`` is a Shop (not a World); ``channel`` is an enum name."""
    with shop_context(shop):
        client = cl.Client.objects.create(
            name=name,
            phone=phone,
            email=email,
            channel=cl.Client.Channel[channel],
            language=language,
        )
        if created_at is not None:
            cl.Client.objects.filter(pk=client.pk).update(created_at=created_at)
            client.refresh_from_db()
    return client


def clients_of(shop):
    with shop_context(shop):
        return list(cl.Client.objects.order_by("pk"))


def attach(appointment, client):
    """Link an Appointment saved by ``make_appointment`` to a Client."""
    with shop_context(appointment.shop):
        appointment.client = client
        appointment.save(update_fields=["client"])
    return appointment


def appointment_of(world, client, start=None, **kwargs):
    """A Booked Appointment of the Client (Ali, Skin fade, Monday 10:00), saved directly."""
    start = at("10:00") if start is None else start
    return attach(make_appointment(world.ali, world.skin_fade, start, **kwargs), client)


def set_status(appointment, name):
    with shop_context(appointment.shop):
        booking.Appointment.objects.filter(pk=appointment.pk).update(
            status=booking.Appointment.Status[name]
        )
    appointment.refresh_from_db()


# --- Messages -----------------------------------------------------------------------------------


def messages(shop, kind=None):
    """The Shop's Messages, oldest first. ``kind`` is an enum name such as "CONFIRMATION"."""
    with shop_context(shop):
        rows = nm.Message.objects.order_by("created_at", "pk")
        if kind is not None:
            rows = rows.filter(kind=nm.Message.Kind[kind])
        return list(rows)


def only_message(shop, kind=None):
    found = messages(shop, kind)
    assert len(found) == 1, f"expected one Message, found {len(found)}"
    return found[0]


_URL = re.compile(r"https?://[^\s<>\"')]+")


def sent_to_backend():
    """What the recording backend was handed, oldest first (the real, unblanked texts)."""
    from barber.notifications.tests import backends

    return backends.SENT


def raw_of(message):
    """The text the backend received for this Message on its latest delivery attempt.

    The stored Message has its codes and links blanked out, so what a Client sees (the code they
    type, the link they click) comes from here.
    """
    found = [record for record in sent_to_backend() if record["pk"] == message.pk]
    assert found, f"the backend never received Message {message.pk}"
    return found[-1]


def link_tokens(message):
    """The token of each link in what the backend received: the last part of the URL and
    nothing else, so the host and the path words never count as part of a token."""
    urls = _URL.findall(raw_of(message)["body"])
    return [unquote(url.rstrip("/.,").rsplit("/", 1)[-1]) for url in urls]


def code_in(message):
    """The 6-digit Verification Code in the SMS the backend received."""
    body = raw_of(message)["body"]
    match = re.search(r"(?<!\d)\d{6}(?!\d)", body)
    assert match, f"no 6-digit code in: {body!r}"
    return match.group()


def stored_message_text():
    """Everything stored in every Message row, as one string (every Shop, scoping bypassed)."""
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("SELECT row_to_json(t)::text FROM notifications_message t")
        return "\n".join(row[0] for row in cursor.fetchall())


def stored_message_words():
    """The text fields of every stored Message (subject, body, address) as one string."""
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute('SELECT subject, body, "to" FROM notifications_message')
        return "\n".join(" ".join(row) for row in cursor.fetchall())


def age_message(message, created_at):
    """Make a Message look as if it was created at ``created_at``."""
    with shop_context(message.shop):
        nm.Message.objects.filter(pk=message.pk).update(created_at=created_at)


def other_code(code):
    return "000000" if code != "000000" else "111111"


def refusals():
    return (
        verification.WrongCode,
        verification.CodeExpired,
        verification.CodeUsedUp,
    )


def redeem_link(message, *, now):
    """``check_link`` with the token found in the Message. Raises what the code raises."""
    errors = []
    for token in link_tokens(message):
        try:
            return verification.check_link(token, now=now)
        except refusals() as error:
            errors.append(error)
    assert errors, f"no link in: {message.body!r}"
    informative = [e for e in errors if not isinstance(e, verification.WrongCode)]
    raise (informative or errors)[0]


def appointment_via_link(message, *, now):
    """The Appointment a Message's Manage Link opens, or None."""
    for token in link_tokens(message):
        found = manage_links.appointment_for(token, now=now)
        if found is not None:
            return found
    return None


def start_verification(
    *,
    phone=PHONE_LOCAL,
    name="Kai Kruse",
    email="",
    channel="SMS",
    language="de",
    now=NOW,
):
    return verification.start(
        name=name,
        phone=phone,
        email=email,
        channel=cl.Client.Channel[channel],
        language=language,
        now=now,
    )


def verified_client(shop, **kwargs):
    """Run a whole SMS Verification in the Shop and return the Client it produced."""
    with shop_context(shop):
        started = start_verification(**kwargs)
        code = code_in(messages(shop, "VERIFICATION")[-1])
        return verification.check_code(started, code, now=kwargs.get("now", NOW))


def mentions_date(body, day):
    """The body names the local date in a common German or English format."""
    months_en = ["January", "February", "March", "April", "May", "June", "July", "August"]
    months_de = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August"]
    month = day.month - 1
    options = [
        f"{day.day:02d}.{day.month:02d}.{day.year}",
        f"{day.day}.{day.month}.{day.year}",
        f"{day.day:02d}.{day.month:02d}.",
        f"{day.day}. {months_de[month]}",
        f"{day.day} {months_en[month]}",
        f"{months_en[month]} {day.day}",
        f"{months_en[month][:3]} {day.day}",
        f"{day.day} {months_en[month][:3]}",
        day.isoformat(),
        f"{day.day:02d}/{day.month:02d}/{day.year}",
    ]
    return any(option in body for option in options)


def all_database_text(excluding=("notifications_message",)):
    """Every row of every table as JSON text, except the Messages (which must carry the raw
    code or link in order to deliver it). Used to prove only hashes are stored."""
    from django.db import connection

    out = []
    with connection.cursor() as cursor:
        for table in connection.introspection.table_names():
            if table in excluding:
                continue
            cursor.execute(f'SELECT row_to_json(t)::text FROM "{table}" t')
            out.extend(row[0] for row in cursor.fetchall())
    return "\n".join(out)
