"""What the booking views share: the plan gate, reading the chosen Service, Barber, date and
start from the request, and the day and Slot lists.

Every read of Shop data goes through the scoped managers (ADR-0007), so an id of another Shop is
simply not found.
"""

import datetime
import re
from dataclasses import dataclass
from functools import wraps
from zoneinfo import ZoneInfo

from django.conf import settings
from django.http import Http404
from django.shortcuts import render
from django.template.loader import select_template
from django.urls import translate_url
from django.utils.translation import gettext_lazy as _
from django.views.decorators.cache import never_cache

from barber.booking import availability
from barber.shops.models import Service

UTC = datetime.UTC
ANY = "any"
ISO_UTC = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
ID = re.compile(r"\d{1,9}")
SAFE_DESIGN = re.compile(r"[-a-zA-Z0-9_]+")

JUST_TAKEN = _("Just taken: somebody else booked that time a moment ago. Please pick another.")


def booking_plan_only(view):
    """Booking pages do not exist (404) for a Shop on the Site Plan."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        shop = getattr(request, "shop", None)
        if shop is None or not shop.on_booking_plan:
            raise Http404
        return view(request, *args, **kwargs)

    return wrapper


def private_page(view):
    """Pages that carry a token or a Client's details are never stored by a browser or proxy."""
    return never_cache(view)


def base_template(shop):
    """The Shop's design base template if it has one, else the shared Site base."""
    names = []
    if SAFE_DESIGN.fullmatch(shop.design or ""):
        names.append(f"sites/{shop.design}/base.html")
    names.append("sites/_base/base.html")
    return select_template(names).template.name


def language_links(request):
    """The same step (path and query) in every language, for the language switch."""
    links = []
    for code, _name in settings.LANGUAGES:
        href = translate_url(request.get_full_path(), code)
        links.append({"code": code, "href": href})
    return links


def render_page(request, template, context=None, status=200):
    shop = request.shop
    context = {
        "shop": shop,
        "base_template": base_template(shop),
        "language_links": language_links(request),
        **(context or {}),
    }
    return render(request, template, context, status=status)


def zone_of(shop):
    return ZoneInfo(shop.time_zone)


def iso(moment):
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_start(value):
    """``2027-03-08T09:00:00Z`` -> an aware UTC datetime. Anything else is a 404."""
    if not ISO_UTC.fullmatch(value or ""):
        raise Http404
    try:
        return datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        raise Http404 from None


def parse_date(value):
    if not ISO_DATE.fullmatch(value or ""):
        raise Http404
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        raise Http404 from None


@dataclass
class Choice:
    """A Service and a Barber (None for "any Barber") that the Client has chosen."""

    service: Service
    barber: object
    offers: list  # [(Barber, Terms)] of the Barbers who offer the Service

    @property
    def barber_param(self):
        return ANY if self.barber is None else self.barber.pk

    @property
    def terms(self):
        """The terms of the chosen Barber, or of every offering Barber for "any"."""
        return [t for b, t in self.offers if self.barber is None or b.pk == self.barber.pk]

    @property
    def price_range(self):
        prices = [t.price for t in self.terms]
        return min(prices), max(prices)

    @property
    def duration_range(self):
        durations = [t.duration_minutes for t in self.terms]
        return min(durations), max(durations)


def resolve_choice(service_value, barber_value, now):
    """The online-bookable Service and a Barber who offers it, or Http404."""
    if not ID.fullmatch(service_value or ""):
        raise Http404
    service = Service.objects.filter(pk=int(service_value), staff_entry_only=False).first()
    if service is None:
        raise Http404
    offers = availability.offers(service, now=now)
    if not offers:
        raise Http404
    if barber_value == ANY:
        return Choice(service, None, offers)
    if not ID.fullmatch(barber_value or ""):
        raise Http404
    for barber, _terms in offers:
        if barber.pk == int(barber_value):
            return Choice(service, barber, offers)
    raise Http404


def list_days(choice, shop, now, ignoring=None):
    """Every day from today to the end of the Booking Horizon, with whether it has Slots."""
    today = now.astimezone(zone_of(shop)).date()
    days = []
    for offset in range(shop.booking_horizon_days + 1):
        day = today + datetime.timedelta(days=offset)
        starts = list_slots(choice, shop, day, now, ignoring=ignoring)
        days.append({"date": day, "has_slots": bool(starts)})
    return days


def slot_items(starts, shop):
    """Start times as the pages show them: the ISO UTC value for links, the local time to read."""
    zone = zone_of(shop)
    return [{"iso": iso(start), "local": start.astimezone(zone)} for start in starts]


def list_slots(choice, shop, day, now, ignoring=None):
    starts = availability.slots(
        choice.service, day, barber=choice.barber, now=now, ignoring=ignoring
    )
    return slot_items(starts, shop)
