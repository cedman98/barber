"""Small helpers shared by the booking tests: dates, times, lazy module access, thread races.

Nothing here imports the booking code at module level. ``av``, ``booking`` and ``shops`` are
proxies that import ``barber.booking.availability``, ``barber.booking.models`` and
``barber.shops.models`` on first use, so a missing module fails the one test that uses it and
never stops pytest from collecting the rest of the suite.

Fixture Shop calendar (from the spec, section 10): now is Monday 2027-03-01 08:00 in Berlin.
"""

import datetime
import importlib
import threading
from zoneinfo import ZoneInfo

from django.db import connections

from barber.tenancy.context import shop_context

BERLIN = ZoneInfo("Europe/Berlin")
UTC = datetime.UTC


class _LazyModule:
    def __init__(self, path):
        self._path = path

    def __getattr__(self, name):
        return getattr(importlib.import_module(self._path), name)


av = _LazyModule("barber.booking.availability")
booking = _LazyModule("barber.booking.models")
shops = _LazyModule("barber.shops.models")

# Dates used throughout. All of them are in 2027.
TODAY = datetime.date(2027, 3, 1)  # Monday
MON = datetime.date(2027, 3, 8)
TUE = datetime.date(2027, 3, 9)
WED = datetime.date(2027, 3, 10)
SAT = datetime.date(2027, 3, 13)
NEXT_MON = datetime.date(2027, 3, 15)


def t(clock):
    """'10:15' -> datetime.time(10, 15)."""
    return datetime.time.fromisoformat(clock)


def local(day, clock="00:00", tz=BERLIN):
    """An aware datetime for a local date ('2027-03-08' or a date) and wall-clock time."""
    if isinstance(day, str):
        day = datetime.date.fromisoformat(day)
    return datetime.datetime.combine(day, t(clock), tzinfo=tz)


def at(clock, day=MON):
    """A Berlin wall-clock moment on ``day`` (default: Monday 2027-03-08, the spec date)."""
    return local(day, clock)


def utc(*args):
    return datetime.datetime(*args, tzinfo=UTC)


NOW = local(TODAY, "08:00")


def hhmm(moments, tz=BERLIN):
    """Local 'HH:MM' strings for a list of aware datetimes, to read slot lists at a glance."""
    return [m.astimezone(tz).strftime("%H:%M") for m in moments]


def clock_range(first, last, step=15):
    """'HH:MM' strings from ``first`` to ``last`` inclusive, every ``step`` minutes."""
    day = datetime.date(2000, 1, 1)
    current = datetime.datetime.combine(day, t(first))
    end = datetime.datetime.combine(day, t(last))
    out = []
    while current <= end:
        out.append(current.strftime("%H:%M"))
        current += datetime.timedelta(minutes=step)
    return out


def rule_names(rules):
    return {rule.name for rule in rules}


def run_together(shop, jobs):
    """Run each zero-argument job in its own thread, released at the same moment.

    Every thread enters its own ``shop_context`` (a new thread starts with no current Shop) and
    uses its own database connection. Returns one result per job, in order. A job that raised
    gives the exception object instead, so tests can count the winners and the losers.
    """
    barrier = threading.Barrier(len(jobs))
    results = [None] * len(jobs)

    def worker(index, job):
        try:
            barrier.wait(timeout=30)
            with shop_context(shop):
                results[index] = job()
        except BaseException as exc:  # noqa: BLE001 - the test inspects what each thread raised
            results[index] = exc
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker, args=(i, job)) for i, job in enumerate(jobs)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    return results
