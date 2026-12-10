"""At most 10 Verification starts per IP address per Shop per hour, across phones
(docs/specs/online-booking.md, section 5). It sits on top of the per-phone limit of 3.

Kept in the database (``LimitHit``) as the times of the starts within the last hour, so a restart
does not reset it and all server processes share it. Every attempt to start a Verification counts,
whatever its outcome (even one refused with "choose SMS"), so that probing phones is limited too.
A form with an error never gets that far and uses none of it.
"""

import datetime

from django.conf import settings

from .models import LimitHit

MAX_STARTS_PER_HOUR = 10
ONE_HOUR = datetime.timedelta(hours=1)


def client_ip(request):
    """The Client's address: ``settings.CLIENT_IP_HEADER`` from request.META if that is set and
    present (a proxy we run sets it), else REMOTE_ADDR. X-Forwarded-For is never trusted."""
    header = settings.CLIENT_IP_HEADER
    if header and request.META.get(header):
        return request.META[header].strip()
    return request.META.get("REMOTE_ADDR", "")


def hits(kind, ip):
    """The recorded events of this kind from this address (of the current Shop)."""
    return LimitHit.objects.filter(kind=kind, ip=ip)


def record(kind, ip, now):
    LimitHit.objects.create(kind=kind, ip=ip, at=now)


def count_start(shop, ip, now):
    """Count one attempt to start a Verification. False if the IP has used up its hour."""
    kind = LimitHit.Kind.VERIFICATION_START
    hits(kind, ip).filter(at__lte=now - ONE_HOUR).delete()
    if hits(kind, ip).filter(at__gt=now - ONE_HOUR).count() >= MAX_STARTS_PER_HOUR:
        return False
    record(kind, ip, now)
    return True
