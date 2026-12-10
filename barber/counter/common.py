"""What the Counter Screen views share: rendering, dates and times, and lookups.

Every read of Shop data goes through the scoped managers (ADR-0007), so the id of a row of another
Shop is simply not found (404).
"""

import datetime
from zoneinfo import ZoneInfo

from django.shortcuts import render

from barber.booking_site.common import language_links

UTC = datetime.UTC
ISO_DATE = "%Y-%m-%d"


def render_page(request, template, context=None, status=200):
    context = {
        "shop": request.shop,
        "language_links": language_links(request),
        **(context or {}),
    }
    return render(request, template, context, status=status)


def zone_of(shop):
    return ZoneInfo(shop.time_zone)


def local_date(moment, shop):
    return moment.astimezone(zone_of(shop)).date()


def parse_day(value, default):
    """``2027-03-08`` as a date; anything else is ``default`` (the page never breaks on it)."""
    try:
        return datetime.datetime.strptime(value or "", ISO_DATE).date()
    except ValueError:
        return default


def start_of(day, clock_time, shop):
    """The moment of a local date and wall-clock time in the Shop's time zone, or None if that
    time does not exist (the hour skipped when the clocks go forward). A time that happens twice
    (when the clocks go back) is its first occurrence."""
    wall = datetime.datetime.combine(day, clock_time)
    moment = wall.replace(tzinfo=zone_of(shop)).astimezone(UTC)
    if moment.astimezone(zone_of(shop)).replace(tzinfo=None) != wall:
        return None
    return moment
