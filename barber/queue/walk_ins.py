"""The Walk-in Queue and Squeeze-ins (docs/specs/queue.md).

Everything here runs inside ``shop_context(shop)`` and only ever sees that Shop's data through the
scoped managers (ADR-0007). A Barber, Service or Walk-in of another Shop raises ``WrongShop``
(from ``barber.booking.availability``) before anything is read or written.

Every function takes ``now``, an aware datetime; a naive one raises ValueError. The Queue is per
day, and "the day" is the local date in the Shop's time zone.

Writers take turns by locking rows: a Walk-in's own row first, then its Barber's row (so a Barber
has at most one Walk-in In the Chair; Postgres also enforces that with a partial unique
constraint), and the Shop's row when the order of the Queue changes.
"""

import datetime
import math
from dataclasses import dataclass

from django.db import transaction
from django.db.models import Max

from barber.booking import availability as av
from barber.booking.models import Appointment
from barber.shops.models import Barber, Shop
from barber.tenancy.context import require_current_shop

from .models import WalkIn

WrongShop = av.WrongShop

NAME_KEPT_DAYS = 30
ONE_MICROSECOND = datetime.timedelta(microseconds=1)


class NotOffered(Exception):
    """The Barber does not offer the Service."""


class NotWaiting(Exception):
    """The Walk-in is not Waiting, so this cannot be done to it."""


class NotInTheChair(Exception):
    """The Walk-in is not In the Chair, so this cannot be done to it."""


class BarberBusy(Exception):
    """The Barber already has a Walk-in In the Chair."""


class CannotUndo(Exception):
    """Nothing to undo, or the step was not taken on the same day (Shop's time zone)."""


class SqueezeIn(Exception):
    """Starting the Walk-in would run past the start of the Barber's next Booked Appointment.

    Staff may go ahead with ``accept_squeeze_in=True``; the Appointment is never moved.
    """

    def __init__(self, overrun_minutes, appointment):
        super().__init__(f"The Walk-in would overrun an Appointment by {overrun_minutes} minutes.")
        self.overrun_minutes = overrun_minutes
        self.appointment = appointment


@dataclass
class QueueEntry:
    walk_in: WalkIn
    estimated_start: datetime.datetime | None  # None: not today


# --- Helpers ------------------------------------------------------------------------------------


def _begin(now, *rows):
    """The current Shop and ``now`` in UTC; refuses a naive ``now`` and rows of another Shop."""
    now = av._utc(now)
    shop = require_current_shop()
    av._check_same_shop(shop, *rows)
    return shop, now


def _sync(walk_in, fresh):
    """Copy the saved state onto the object the caller holds, so it is not left stale."""
    for field in WalkIn._meta.concrete_fields:
        setattr(walk_in, field.attname, getattr(fresh, field.attname))
        if field.is_relation:
            walk_in._state.fields_cache.pop(field.name, None)


def _lock_walk_in(walk_in):
    """The Walk-in's current row, locked until the end of the transaction."""
    return WalkIn.objects.select_for_update().get(pk=walk_in.pk)


def _lock_barber(barber_id):
    return Barber.objects.select_for_update().get(pk=barber_id)


def _lock_queue(shop):
    """Make writers of the Shop's Queue order take turns (call inside a transaction)."""
    Shop.objects.select_for_update().get(pk=shop.pk)


def _end_stale_days(shop, now):
    """Walk-ins still Waiting from an earlier day become Left, and those still In the Chair become
    Completed (spec section 6).

    They are recorded as having left at the very end of the day they were added, so undoing it
    on a later day is refused.
    """
    zone = av._zone(shop)
    today_start, _ = av._day_bounds(now.astimezone(zone).date(), zone)
    stale = WalkIn.objects.filter(status=WalkIn.Status.WAITING, added_at__lt=today_start)
    for walk_in in list(stale):
        day = walk_in.added_at.astimezone(zone).date()
        left_at = av._day_bounds(day, zone)[1] - ONE_MICROSECOND
        WalkIn.objects.filter(pk=walk_in.pk, status=WalkIn.Status.WAITING).update(
            status=WalkIn.Status.LEFT, finished_at=left_at
        )
    # Walk-ins still In the Chair from an earlier day were served: they become Completed.
    forgotten = WalkIn.objects.filter(status=WalkIn.Status.IN_THE_CHAIR, started_at__lt=today_start)
    for walk_in in list(forgotten):
        day = walk_in.started_at.astimezone(zone).date()
        done_at = av._day_bounds(day, zone)[1] - ONE_MICROSECOND
        WalkIn.objects.filter(pk=walk_in.pk, status=WalkIn.Status.IN_THE_CHAIR).update(
            status=WalkIn.Status.COMPLETED, finished_at=done_at
        )


def _terms(barber, service):
    return av._terms_by_barber(service, [barber])[barber.pk]


# --- Adding and reading -------------------------------------------------------------------------


def add(name, barber, service, *, now):
    """A Walk-in joins the end of the Shop's Queue, with the Barber's duration for the Service."""
    shop, now = _begin(now, barber, service)
    terms = _terms(barber, service)
    if not terms.offered:
        raise NotOffered("The Barber does not offer this Service.")
    with transaction.atomic():
        _lock_queue(shop)
        _end_stale_days(shop, now)
        last = WalkIn.objects.aggregate(last=Max("position"))["last"]
        return WalkIn.objects.create(
            name=name,
            barber=barber,
            service=service,
            duration_minutes=terms.duration_minutes,
            added_at=now,
            position=1 if last is None else last + 1,
            status=WalkIn.Status.WAITING,
        )


def in_the_chair(*, now):
    """The Walk-ins being served right now."""
    shop, now = _begin(now)
    _end_stale_days(shop, now)
    return list(WalkIn.objects.filter(status=WalkIn.Status.IN_THE_CHAIR))


def waiting(*, now):
    """Today's Waiting Walk-ins in Queue order, each with the estimated start (spec section 4)."""
    shop, now = _begin(now)
    _end_stale_days(shop, now)
    zone = av._zone(shop)
    today = now.astimezone(zone).date()
    day_start, day_end = av._day_bounds(today, zone)
    queue = list(
        WalkIn.objects.filter(
            status=WalkIn.Status.WAITING, added_at__gte=day_start, added_at__lt=day_end
        ).select_related("barber")
    )
    chair_ends = {}
    for served in WalkIn.objects.filter(status=WalkIn.Status.IN_THE_CHAIR):
        started = served.started_at if served.started_at is not None else now
        end = started + datetime.timedelta(minutes=served.duration_minutes)
        chair_ends[served.barber_id] = max(chair_ends.get(served.barber_id, now), end)

    cursors = {}  # Barber pk -> when the Barber is next free, or None for "not today"
    blockers = {}
    rotas = {}
    entries = []
    for walk_in in queue:
        barber = walk_in.barber
        if barber.pk not in cursors:
            facts = av._load_facts(zone, barber, today, with_appointments=False)
            booked = Appointment.objects.filter(
                barber=barber, status=Appointment.Status.BOOKED, **av._window(zone, today)
            ).values_list("starts_at", "ends_at")
            rotas[barber.pk] = sorted(facts.rota)
            blockers[barber.pk] = facts.closures + facts.absences + list(booked)
            cursors[barber.pk] = max(now, chair_ends.get(barber.pk, now))
        start = None
        if cursors[barber.pk] is not None:
            duration = datetime.timedelta(minutes=walk_in.duration_minutes)
            start = _first_fit(cursors[barber.pk], duration, rotas[barber.pk], blockers[barber.pk])
            cursors[barber.pk] = None if start is None else start + duration
        entries.append(QueueEntry(walk_in, start))
    return entries


def _first_fit(cursor, duration, rota, blockers):
    """The earliest start at or after ``cursor`` where ``duration`` fits inside one Rota interval
    and clear of every blocker (Closure, Absence, Booked Appointment), or None."""
    for interval_start, interval_end in rota:
        start = max(cursor, interval_start)
        while start + duration <= interval_end:
            hits = [b for b in blockers if av._overlaps((start, start + duration), b)]
            if not hits:
                return start
            start = max(b[1] for b in hits)
    return None


# --- Changing the Queue -------------------------------------------------------------------------


def _move(walk_in, now, step_up):
    shop, now = _begin(now, walk_in)
    with transaction.atomic():
        _lock_queue(shop)
        _end_stale_days(shop, now)
        fresh = _lock_walk_in(walk_in)
        if fresh.status != WalkIn.Status.WAITING:
            raise NotWaiting("Only a Waiting Walk-in can be moved.")
        others = WalkIn.objects.filter(status=WalkIn.Status.WAITING)
        if step_up:
            neighbour = others.filter(position__lt=fresh.position).order_by("-position").first()
        else:
            neighbour = others.filter(position__gt=fresh.position).order_by("position").first()
        if neighbour is not None:
            fresh.position, neighbour.position = neighbour.position, fresh.position
            fresh.save(update_fields=["position"])
            neighbour.save(update_fields=["position"])
    _sync(walk_in, fresh)


def move_up(walk_in, *, now):
    """Swap with the Waiting Walk-in before it in the Shop's Queue; nothing at the front."""
    _move(walk_in, now, step_up=True)


def move_down(walk_in, *, now):
    """Swap with the Waiting Walk-in after it in the Shop's Queue; nothing at the end."""
    _move(walk_in, now, step_up=False)


def change_barber(walk_in, barber, *, now):
    """Give a Waiting Walk-in to another Barber, who must offer the Service. The place in the
    Queue stays; the duration is copied again from the new Barber."""
    _, now = _begin(now, walk_in, barber)
    with transaction.atomic():
        fresh = _lock_walk_in(walk_in)
        if fresh.status != WalkIn.Status.WAITING:
            raise NotWaiting("The Barber can only be changed while the Walk-in is Waiting.")
        terms = _terms(barber, fresh.service)
        if not terms.offered:
            raise NotOffered("The Barber does not offer this Service.")
        fresh.barber = barber
        fresh.duration_minutes = terms.duration_minutes
        fresh.save(update_fields=["barber", "duration_minutes"])
    _sync(walk_in, fresh)


# --- The life of a Walk-in ----------------------------------------------------------------------


def _next_appointment(barber, now):
    return (
        Appointment.objects.filter(
            barber=barber, status=Appointment.Status.BOOKED, starts_at__gte=now
        )
        .order_by("starts_at")
        .first()
    )


def start(walk_in, *, now, accept_squeeze_in=False):
    """Waiting -> In the Chair. Staff may start any Waiting Walk-in, in any order.

    Raises BarberBusy if the Barber has a Walk-in In the Chair. If the Service would run past the
    start of the Barber's next Booked Appointment, raises SqueezeIn (with the overrun in minutes)
    unless ``accept_squeeze_in``; then the Walk-in starts marked as a Squeeze-in. Nothing else
    ever warns.
    """
    _, now = _begin(now, walk_in)
    with transaction.atomic():
        fresh = _lock_walk_in(walk_in)
        if fresh.status != WalkIn.Status.WAITING:
            raise NotWaiting("Only a Waiting Walk-in can be started.")
        barber = _lock_barber(fresh.barber_id)
        if WalkIn.objects.filter(barber=barber, status=WalkIn.Status.IN_THE_CHAIR).exists():
            raise BarberBusy("The Barber already has a Walk-in In the Chair.")
        end = now + datetime.timedelta(minutes=fresh.duration_minutes)
        appointment = _next_appointment(barber, now)
        squeeze_in = False
        if appointment is not None and end > appointment.starts_at:
            overrun = math.ceil((end - appointment.starts_at).total_seconds() / 60)
            if not accept_squeeze_in:
                raise SqueezeIn(overrun, appointment)
            squeeze_in = True
        fresh.status = WalkIn.Status.IN_THE_CHAIR
        fresh.started_at = now
        fresh.squeeze_in = squeeze_in
        fresh.save(update_fields=["status", "started_at", "squeeze_in"])
    _sync(walk_in, fresh)


def complete(walk_in, *, now):
    """In the Chair -> Completed."""
    _, now = _begin(now, walk_in)
    with transaction.atomic():
        fresh = _lock_walk_in(walk_in)
        if fresh.status != WalkIn.Status.IN_THE_CHAIR:
            raise NotInTheChair("Only a Walk-in In the Chair can be completed.")
        fresh.status = WalkIn.Status.COMPLETED
        fresh.finished_at = now
        fresh.save(update_fields=["status", "finished_at"])
    _sync(walk_in, fresh)


def leave(walk_in, *, now):
    """Waiting -> Left (gave up before being served)."""
    _, now = _begin(now, walk_in)
    with transaction.atomic():
        fresh = _lock_walk_in(walk_in)
        if fresh.status != WalkIn.Status.WAITING:
            raise NotWaiting("Only a Waiting Walk-in can leave.")
        fresh.status = WalkIn.Status.LEFT
        fresh.finished_at = now
        fresh.save(update_fields=["status", "finished_at"])
    _sync(walk_in, fresh)


def undo(walk_in, *, now):
    """Take back the last step, on the same day (Shop's time zone) only. In the Chair goes back
    to Waiting, Completed to In the Chair, Left to Waiting; the place in the Queue is kept.

    Raises CannotUndo for a Waiting Walk-in or a step taken on an earlier day, and BarberBusy if
    taking a Completed Walk-in back would put a second one In the Chair for the Barber.
    """
    shop, now = _begin(now, walk_in)
    zone = av._zone(shop)
    status = WalkIn.Status
    with transaction.atomic():
        fresh = _lock_walk_in(walk_in)
        if fresh.status == status.WAITING:
            raise CannotUndo("There is nothing to undo.")
        stepped_at = fresh.started_at if fresh.status == status.IN_THE_CHAIR else fresh.finished_at
        today = now.astimezone(zone).date()
        if stepped_at is None or stepped_at.astimezone(zone).date() != today:
            raise CannotUndo("Only a step taken today can be undone.")
        if fresh.added_at.astimezone(zone).date() != today:
            # Back in the Queue, it would be ended as a past day's Walk-in on the next read.
            raise CannotUndo("Only a step taken today can be undone.")
        if fresh.status == status.IN_THE_CHAIR:
            fresh.status, fresh.started_at, fresh.squeeze_in = status.WAITING, None, False
        elif fresh.status == status.COMPLETED:
            _lock_barber(fresh.barber_id)
            others = WalkIn.objects.filter(
                barber=fresh.barber_id, status=status.IN_THE_CHAIR
            ).exclude(pk=fresh.pk)
            if others.exists():
                raise BarberBusy("The Barber already has a Walk-in In the Chair.")
            fresh.status, fresh.finished_at = status.IN_THE_CHAIR, None
        else:
            fresh.status, fresh.finished_at = status.WAITING, None
        fresh.save(update_fields=["status", "started_at", "squeeze_in", "finished_at"])
    _sync(walk_in, fresh)


# --- Data ---------------------------------------------------------------------------------------


def anonymise(*, now):
    """Blank the name of every Walk-in added more than 30 days ago; the visit stays. Returns how
    many names were blanked."""
    _, now = _begin(now)
    cutoff = now - datetime.timedelta(days=NAME_KEPT_DAYS)
    return WalkIn.objects.filter(added_at__lt=cutoff).exclude(name="").update(name="")
