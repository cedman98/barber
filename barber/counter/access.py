"""Who may use the Counter Screen (docs/specs/counter.md, section 1).

A login is a mark in the session naming the Shop it was made for, so it is worth nothing on another
Shop's domain. Wrong passwords are counted per Shop and per device (client IP address) in the
database, by the times they happened, so the clock the views use decides when a lock ends.
"""

import datetime
from functools import wraps
from zoneinfo import ZoneInfo

from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.cache import never_cache

from barber.booking_site import limits
from barber.booking_site.common import booking_plan_only
from barber.booking_site.models import LimitHit

SESSION_KEY = "counter_shop_id"
LOGIN_LASTS = datetime.timedelta(days=30)
MAX_WRONG = 10
WINDOW = datetime.timedelta(minutes=15)
LOCKED_FOR = datetime.timedelta(minutes=15)


def _failures(ip):
    return limits.hits(LimitHit.Kind.COUNTER_LOGIN_FAILURE, ip)


def is_locked(shop, ip, now):
    """Locked while the tenth wrong password within 15 minutes is less than 15 minutes ago.
    Attempts made while locked are refused and not counted, so the latest wrong password is the
    one that locked the login."""
    latest = list(_failures(ip).order_by("-at").values_list("at", flat=True)[:MAX_WRONG])
    if len(latest) < MAX_WRONG:
        return False
    return latest[0] - latest[-1] < WINDOW and latest[0] + LOCKED_FOR > now


def count_wrong_password(shop, ip, now):
    """Count one wrong password (kept in the database: it survives restarts and is shared by all
    server processes). The tenth within 15 minutes locks the login for 15 minutes."""
    _failures(ip).filter(at__lte=now - WINDOW - LOCKED_FOR).delete()
    limits.record(LimitHit.Kind.COUNTER_LOGIN_FAILURE, ip, now)


def forget_wrong_passwords(shop, ip):
    _failures(ip).delete()


def log_in(request):
    request.session.cycle_key()
    request.session[SESSION_KEY] = request.shop.pk
    request.session.set_expiry(int(LOGIN_LASTS.total_seconds()))


def log_out(request):
    request.session.flush()


def is_logged_in(request):
    return request.session.get(SESSION_KEY) == request.shop.pk


def counter_only(view):
    """A Counter Screen page: only for a Booking Plan Shop (else 404) and only when logged in
    (else the login page). Times on the page are the Shop's local times. Never cached."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not is_logged_in(request):
            return redirect("counter:login")
        timezone.activate(ZoneInfo(request.shop.time_zone))
        try:
            return view(request, *args, **kwargs)
        finally:
            timezone.deactivate()

    return booking_plan_only(never_cache(wrapper))
