"""Deleting Client data (docs/specs/clients.md, section 7).

A Client with no Appointment in the last 24 months, created more than 24 months ago, is deleted
with their Client Notes and Verified Devices. Their Appointments stay, without the Client. A Shop
can also have one Client deleted at any time. Runs inside ``shop_context(shop)``.
"""

import datetime
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Exists, OuterRef

from barber.booking.models import Appointment
from barber.notifications.models import Message
from barber.tenancy.context import CrossShopAccess, require_current_shop

from .models import Client, ManageLink, Verification, VerifiedDevice
from .secrets_support import aware_utc

RETENTION_MONTHS = 24
# Every Message is deleted this long after it was created, whoever it was for.
MESSAGES_KEPT = datetime.timedelta(days=90)
# Verifications of people who never became Clients hold a name and phone; keep them a day past
# their expiry (the hourly limit needs the last hour), then drop them.
VERIFICATION_KEPT = datetime.timedelta(days=1)


def delete_client(client):
    """Delete the Client with their Client Notes, Verified Devices and Messages. Appointments
    stay."""
    shop = require_current_shop()
    if client.shop_id != shop.pk:
        raise CrossShopAccess("The Client belongs to another Shop.")
    with transaction.atomic():
        Message.objects.filter(client=client).delete()
        client.delete()


def _months_before(moment, months, zone):
    """The same local date and time ``months`` calendar months earlier in the Shop's zone."""
    local = moment.astimezone(zone)
    total = local.year * 12 + (local.month - 1) - months
    year, month = divmod(total, 12)
    day = min(local.day, _days_in_month(year, month + 1))
    return local.replace(year=year, month=month + 1, day=day).astimezone(datetime.UTC)


def _days_in_month(year, month):
    first = datetime.date(year, month, 1)
    following = datetime.date(year + month // 12, month % 12 + 1, 1)
    return (following - first).days


def purge(*, now):
    """Delete the Clients that qualify, in the current Shop. Returns how many."""
    now = aware_utc(now)
    shop = require_current_shop()
    line = _months_before(now, RETENTION_MONTHS, ZoneInfo(shop.time_zone))
    recent_contact = Appointment.objects.filter(client=OuterRef("pk"), starts_at__gte=line)
    stale = Client.objects.filter(created_at__lt=line).exclude(Exists(recent_contact))
    count = 0
    for client in stale:
        delete_client(client)
        count += 1
    VerifiedDevice.objects.filter(expires_at__lt=now).delete()
    # A Manage Link stops working once its Appointment has ended; also drop those whose
    # Appointment is gone.
    live = Appointment.objects.filter(ends_at__gt=now).values("pk")
    ManageLink.objects.exclude(appointment_pk__in=live).delete()
    Message.objects.filter(created_at__lt=now - MESSAGES_KEPT).delete()
    Verification.objects.filter(expires_at__lt=now - VERIFICATION_KEPT).delete()
    return count
