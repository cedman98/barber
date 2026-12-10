"""At most 10 Verification starts per IP address per Shop per hour, across phones
(docs/specs/online-booking.md, section 5). It sits on top of the per-phone limit of 3.

Kept in the cache as the times of the starts within the last hour. Every attempt to start a
Verification counts, whatever its outcome (even one refused with "choose SMS"), so that probing
phones is limited too. A form with an error never gets that far and uses none of it.
"""

import datetime

from django.conf import settings
from django.core.cache import cache

MAX_STARTS_PER_HOUR = 10
ONE_HOUR = datetime.timedelta(hours=1)


def client_ip(request):
    """The Client's address: ``settings.CLIENT_IP_HEADER`` from request.META if that is set and
    present (a proxy we run sets it), else REMOTE_ADDR. X-Forwarded-For is never trusted."""
    header = settings.CLIENT_IP_HEADER
    if header and request.META.get(header):
        return request.META[header].strip()
    return request.META.get("REMOTE_ADDR", "")


def _key(shop, ip):
    return f"booking:verification-starts:{shop.pk}:{ip}"


def _recent(shop, ip, now):
    cutoff = (now - ONE_HOUR).timestamp()
    return [stamp for stamp in cache.get(_key(shop, ip), []) if stamp > cutoff]


def count_start(shop, ip, now):
    """Count one attempt to start a Verification. False if the IP has used up its hour."""
    recent = _recent(shop, ip, now)
    if len(recent) >= MAX_STARTS_PER_HOUR:
        return False
    cache.set(_key(shop, ip), [*recent, now.timestamp()], timeout=int(ONE_HOUR.total_seconds()))
    return True
