"""The Manage Link: a private link to one Appointment (docs/specs/clients.md, section 4).

The token is shown once (in the Message) and only its hash is stored. The link works while the
Appointment is Booked and has not ended; it follows the Appointment if it is rescheduled.
"""

from barber.booking.availability import WrongShop
from barber.booking.models import Appointment
from barber.tenancy.context import require_current_shop

from .models import ManageLink
from .secrets_support import aware_utc, hash_secret, new_token

PURPOSE = "manage-link"


def create(appointment, *, now):
    """A new Manage Link for the Appointment. Returns the raw token."""
    now = aware_utc(now)
    shop = require_current_shop()
    if appointment.shop_id != shop.pk:
        raise WrongShop(f"Appointment {appointment.pk} belongs to another Shop.")
    token = new_token()
    ManageLink.objects.create(
        appointment_pk=appointment.pk, token_hash=hash_secret(PURPOSE, token), created_at=now
    )
    return token


def appointment_for(raw_token, *, now):
    """The Appointment the token opens, or None (unknown token, another Shop, ended, Cancelled
    or has an outcome)."""
    now = aware_utc(now)
    if not raw_token:
        return None
    link = ManageLink.objects.filter(token_hash=hash_secret(PURPOSE, raw_token)).first()
    if link is None:
        return None
    appointment = (
        Appointment.objects.filter(pk=link.appointment_pk)
        .select_related("barber", "service")
        .first()
    )
    if appointment is None:
        return None
    if appointment.status != Appointment.Status.BOOKED or appointment.ends_at <= now:
        return None
    return appointment
