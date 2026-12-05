"""Helpers for the Queue tests. Nothing here imports the Queue code at module level.

``wi`` and ``queue_models`` proxy ``barber.queue.walk_ins`` and ``barber.queue.models``, imported
on first use, so a missing module fails the one test that uses it and never stops collection.

Calendar: the tests live on Monday 2027-03-08 (``MON``) in the fixture Shop. Ali's Rota is
10:00-14:00 and 15:00-19:00, Ben's is 09:00-17:00. Ali's Skin fade takes 30 minutes, Ben's 45.
Ali does not offer Beard trim.
"""

import datetime
import importlib

from barber.booking.tests.helpers import MON, at, local  # noqa: F401 - re-exported for the tests
from barber.tenancy.context import shop_context


class _LazyModule:
    def __init__(self, path):
        self._path = path

    def __getattr__(self, name):
        return getattr(importlib.import_module(self._path), name)


wi = _LazyModule("barber.queue.walk_ins")
queue_models = _LazyModule("barber.queue.models")


def status(name):
    return queue_models.WalkIn.Status[name]


def make_walk_in(
    barber,
    service,
    *,
    name="Walk-in",
    state="WAITING",
    added_at=None,
    started_at=None,
    finished_at=None,
    duration=None,
    squeeze_in=False,
):
    """A Walk-in saved directly, with no rule checks, at the end of the Shop's Queue.

    ``state`` is a status name. Duration defaults to the Service's default (not the Barber's
    override), so pass it when a test needs the Barber's own value.
    """
    duration = service.default_duration_minutes if duration is None else duration
    added_at = at("09:00") if added_at is None else added_at
    with shop_context(barber.shop):
        last = queue_models.WalkIn.objects.order_by("-position").first()
        return queue_models.WalkIn.objects.create(
            name=name,
            barber=barber,
            service=service,
            duration_minutes=duration,
            added_at=added_at,
            position=1 if last is None else last.position + 1,
            status=status(state),
            started_at=started_at,
            finished_at=finished_at,
            squeeze_in=squeeze_in,
        )


def reload(walk_in):
    with shop_context(walk_in.shop):
        return queue_models.WalkIn.objects.get(pk=walk_in.pk)


def order(entries):
    """Names of the Waiting Walk-ins in the order the counter screen shows them."""
    return [entry.walk_in.name for entry in entries]


def estimates(entries):
    """Name -> estimated start (an aware datetime, or None for "not today")."""
    return {entry.walk_in.name: entry.estimated_start for entry in entries}


def days_ago(now, days, minutes=0):
    return now - datetime.timedelta(days=days, minutes=minutes)
