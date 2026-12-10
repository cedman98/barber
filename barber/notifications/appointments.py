"""Messages about an Appointment: Confirmation, Change, Cancellation and Reminder
(docs/specs/clients.md, section 5).

All of them go to the Appointment's Client on the Client's chosen channel, in the Client's
language, with a fresh Manage Link. An Appointment with no Client gets nothing. Everything runs
inside ``shop_context(shop)``; ``now`` is an aware datetime.
"""

import datetime
from zoneinfo import ZoneInfo

from django.db.models import F
from django.utils import formats, translation

from barber.booking.availability import WrongShop
from barber.booking.models import Appointment
from barber.clients import links, manage_links
from barber.clients.models import Client
from barber.clients.secrets_support import aware_utc
from barber.shops.models import Shop
from barber.tenancy.context import require_current_shop

from .models import Message
from .sending import send

REMINDER_FROM = datetime.timedelta(hours=23)
REMINDER_UNTIL = datetime.timedelta(hours=25)
REMINDER_NEEDS_NOTICE = datetime.timedelta(hours=24)

# How a date is written in each language (the order of day and month differs).
DATE_FORMATS = {"de": "j. F Y", "en": "j F Y"}


def _notify(kind, appointment, now):
    now = aware_utc(now)
    shop = require_current_shop()
    if appointment.shop_id != shop.pk:
        raise WrongShop(f"Appointment {appointment.pk} belongs to another Shop.")
    if appointment.client_id is None:
        return None
    client = Client.objects.filter(pk=appointment.client_id).first()
    if client is None:
        return None
    # A Staff Entry may be for a phone that only an email link has "proven" (someone else's): its
    # Messages go to the phone unless an SMS code once proved it. Online ones follow the channel.
    channel = None
    if appointment.source == Appointment.Source.STAFF and not client.phone_verified:
        channel = Client.Channel.SMS
    return send(
        kind,
        client=client,
        channel=channel,
        language=client.language,
        context=context_for(appointment, client, now=now),
        appointment=appointment,
        now=now,
    )


def context_for(appointment, client, *, now):
    """What the Message templates need about the Appointment, with a fresh Manage Link.

    Also used to resend a failed Message with the Appointment as it is now.
    """
    shop = require_current_shop()
    zone = ZoneInfo(shop.time_zone)
    local_start = appointment.starts_at.astimezone(zone)
    token = manage_links.create(appointment, now=now)
    with translation.override(client.language):
        return {
            "service": appointment.service.name,
            "barber": appointment.barber.name,
            "date": formats.date_format(local_start, DATE_FORMATS[client.language]),
            "time": formats.time_format(local_start, "H:i"),
            "manage_url": links.manage_url(shop, token, client.language),
        }


def on_booked(appointment, *, now):
    """Confirmation of a new Appointment."""
    return _notify(Message.Kind.CONFIRMATION, appointment, now)


def on_rescheduled(appointment, *, now):
    """Change message after the Appointment was moved, by either side."""
    return _notify(Message.Kind.CHANGE, appointment, now)


def on_cancelled(appointment, *, now):
    """Cancellation message, by either side."""
    return _notify(Message.Kind.CANCELLATION, appointment, now)


def send_reminders(*, now):
    """Reminders for the current Shop. Returns how many were sent (or tried).

    A Booked Appointment of a Client, starting in 23 to 25 hours, not reminded yet, and made at
    least 24 hours before it starts. Nothing if the Shop has switched Reminders off.
    """
    now = aware_utc(now)
    shop = require_current_shop()
    if not Shop.objects.filter(pk=shop.pk, reminders_enabled=True).exists():
        return 0
    due = (
        Appointment.objects.filter(
            status=Appointment.Status.BOOKED,
            client__isnull=False,
            starts_at__gte=now + REMINDER_FROM,
            starts_at__lte=now + REMINDER_UNTIL,
            # "Made at least 24 hours ahead" counts from the last change (a reschedule).
            booked_at__lte=F("starts_at") - REMINDER_NEEDS_NOTICE,
        )
        # Not reminded for this start time yet; a reschedule makes a new Reminder due.
        .exclude(reminded_for=F("starts_at"))
        .select_related("barber", "service")
    )
    sent = 0
    for appointment in due:
        # Claim it first: the conditional update succeeds for one run only.
        claimed = (
            Appointment.objects.filter(pk=appointment.pk, starts_at=appointment.starts_at)
            .exclude(reminded_for=appointment.starts_at)
            .update(reminded_for=appointment.starts_at)
        )
        if claimed and _notify(Message.Kind.REMINDER, appointment, now) is not None:
            sent += 1
    return sent
