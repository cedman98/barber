"""Rendering, storing and delivering Messages. Reached through ``barber.notifications``.

A Message is rendered from ``templates/notifications/<kind>.<channel>.txt`` in the language of the
Client. For email the first line is the subject, then a blank line, then the body. A backend that
raises marks the Message FAILED; it never raises to the caller. FAILED Messages are retried up to
5 attempts in total, unless they have become useless (clients spec, section 5).

Verification Codes, verification links and Manage Links are secrets: the backend gets the real
text, but the stored Message has them blanked out, and the real text is kept nowhere. So a retry
renders the Message again with a fresh secret instead of reading it back.
"""

import logging

from django.conf import settings
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import translation
from django.utils.module_loading import import_string

from barber.booking.availability import WrongShop
from barber.booking.models import Appointment
from barber.clients.models import Client
from barber.clients.secrets_support import aware_utc
from barber.tenancy.context import require_current_shop

from .models import Message

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 5

# Context entries that are secrets, and what the stored Message shows in their place.
BLANKED = {"code": "******", "link": "[link]", "manage_url": "[link]"}


def _render(kind, channel, language, context):
    with translation.override(language):
        text = render_to_string(f"notifications/{kind}.{channel}.txt", context).strip()
    if channel == Client.Channel.EMAIL:
        subject, _blank, body = text.partition("\n")
        return subject.strip(), body.strip()
    return "", text


def _render_both(kind, channel, language, context):
    """((subject, body) to hand to the backend, (subject, body) to store)."""
    blanked = {key: BLANKED.get(key, value) for key, value in context.items()}
    return _render(kind, channel, language, context), _render(kind, channel, language, blanked)


def _address(client, channel):
    return client.phone if channel == Client.Channel.SMS else client.email


def send(
    kind,
    *,
    client=None,
    to=None,
    channel=None,
    language,
    context,
    appointment=None,
    verification=None,
    now,
):
    """Store a Message and hand it to the backend. Returns the Message (SENT or FAILED).

    ``verification`` is the Verification a code or link is sent for; it lets a failed Message be
    sent again with a fresh code or link while that Verification is still valid.
    """
    now = aware_utc(now)
    shop = require_current_shop()
    for row in (client, appointment, verification):
        if row is not None and row.shop_id != shop.pk:
            raise WrongShop(f"{type(row).__name__} {row.pk} belongs to another Shop.")
    if client is not None:
        channel = channel or client.channel
        to = to or _address(client, channel)
    if not channel or not to:
        raise ValueError("A Message needs a channel and an address.")
    real, stored = _render_both(kind.value, channel, language, {"shop": shop, **context})
    message = Message.objects.create(
        client=client,
        appointment=appointment,
        verification_pk=verification.pk if verification is not None else None,
        channel=channel,
        to=to,
        kind=kind,
        language=language,
        subject=stored[0],
        body=stored[1],
        status=Message.Status.QUEUED,
        attempts=1,
    )
    _deliver(message, real, now)
    return message


def _deliver(message, real, now):
    """One attempt, already counted in ``message.attempts``. The outcome is stored, nothing is
    raised, and the real text is never saved: it is on the instance only during the call."""
    stored = message.subject, message.body
    message.subject, message.body = real
    try:
        import_string(settings.NOTIFICATION_BACKEND)().send(message)
    except Exception as failure:
        # Only the class name: a provider's error text often holds the phone or email address.
        logger.error("Sending Message %s failed (%s).", message.pk, type(failure).__name__)
        message.status = Message.Status.FAILED
    else:
        message.status = Message.Status.SENT
        message.sent_at = now
    finally:
        message.subject, message.body = stored
    message.save(update_fields=["status", "sent_at"])


def _fresh_text(message, now):
    """The Message rendered again as it should read now, with a fresh secret, as
    ((subject, body) for the backend, (subject, body) to store). None if it is no longer worth
    sending: it is useless once its code or link has expired or been replaced, or once its
    Appointment is no longer Booked or has started. A Cancellation is still worth sending while
    its (Cancelled) Appointment would not have started yet.
    """
    from barber.clients import verification as verifying

    from . import appointments

    shop = require_current_shop()
    if message.kind == Message.Kind.VERIFICATION:
        if message.verification_pk is None:
            return None
        context = verifying.reissue(message.verification_pk, now=now)
    else:
        wanted = (
            Appointment.Status.CANCELLED
            if message.kind == Message.Kind.CANCELLATION
            else Appointment.Status.BOOKED
        )
        appointment = (
            Appointment.objects.select_related("barber", "service")
            .filter(pk=message.appointment_id, status=wanted)
            .first()
            if message.appointment_id
            else None
        )
        if appointment is None or appointment.starts_at <= now:
            return None
        client = Client.objects.filter(pk=appointment.client_id).first()
        if client is None:
            return None
        context = appointments.context_for(appointment, client, now=now)
    if context is None:
        return None
    return _render_both(message.kind, message.channel, message.language, {"shop": shop, **context})


def retry_failed(*, now):
    """Try again every FAILED Message of the current Shop that has had fewer than 5 attempts and
    is still worth sending. Returns how many were tried."""
    now = aware_utc(now)
    require_current_shop()
    due = Message.objects.filter(
        status=Message.Status.FAILED, attempts__lt=MAX_ATTEMPTS
    ).values_list("pk", flat=True)
    tried = 0
    for pk in list(due):
        # The row is locked only to claim it. The backend is called after the lock is released;
        # meanwhile the Message is QUEUED, so no other run takes it.
        with transaction.atomic():
            message = Message.objects.select_for_update().get(pk=pk)
            if message.status != Message.Status.FAILED or message.attempts >= MAX_ATTEMPTS:
                continue
            fresh = _fresh_text(message, now)
            if fresh is None:
                continue  # Useless now: left FAILED, never tried again.
            real, stored = fresh
            message.subject, message.body = stored
            message.attempts += 1
            message.status = Message.Status.QUEUED
            message.save(update_fields=["subject", "body", "attempts", "status"])
        _deliver(message, real, now)
        tried += 1
    return tried
