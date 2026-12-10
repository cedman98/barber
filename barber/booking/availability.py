"""Slots, Staff Entries and the life of an Appointment (docs/specs/availability.md).

Everything here runs inside ``shop_context(shop)`` and only ever sees that Shop's data through the
scoped managers (ADR-0007). A Barber or Service of another Shop raises ``WrongShop`` before
anything is read or written.

Times are exact moments (aware, UTC). Opening Hours, the Rota and the Start-time Grid are local
wall-clock times in the Shop's time zone; ``_local_to_utc`` turns them into moments, reading a
repeated autumn time as its first occurrence. All intervals are half-open, ``[start, end)``.
"""

import datetime
import logging
from dataclasses import dataclass, replace
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.db.models import Q, Sum, TextChoices
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from barber.clients.models import Client
from barber.queue.models import WalkIn
from barber.shops.models import Barber, BarberServiceOverride, OpeningHours
from barber.tenancy.context import require_current_shop, shop_context

from .models import Absence, Appointment, Closure, RotaInterval, RotaPattern

logger = logging.getLogger(__name__)
UTC = datetime.UTC
ONE_DAY = datetime.timedelta(days=1)
NEAREST_SLOTS_PER_SIDE = 3
EXCLUSION_VIOLATION = "23P01"  # Postgres error code for a violated exclusion constraint


class Rule(TextChoices):
    """An online rule that a Staff Entry may break. Staff see a warning for each one broken."""

    GRID = "GRID", _("Not on the start-time grid")
    MINIMUM_NOTICE = "MINIMUM_NOTICE", _("Inside the minimum notice")
    BOOKING_HORIZON = "BOOKING_HORIZON", _("Beyond the booking horizon")
    OUTSIDE_ROTA = "OUTSIDE_ROTA", _("Outside the Barber's Rota")
    OUTSIDE_OPENING_HOURS = "OUTSIDE_OPENING_HOURS", _("Outside the Opening Hours")
    CLOSURE = "CLOSURE", _("During a Closure")
    ABSENCE = "ABSENCE", _("During the Barber's Absence")
    BUFFER = "BUFFER", _("Inside the buffer of another Appointment")
    NOT_OFFERED = "NOT_OFFERED", _("The Barber does not offer this Service")


class Reason(TextChoices):
    """Why an existing Appointment no longer fits (spec section 8)."""

    OUTSIDE_ROTA = "OUTSIDE_ROTA", _("Outside the Barber's Rota")
    OUTSIDE_OPENING_HOURS = "OUTSIDE_OPENING_HOURS", _("Outside the Opening Hours")
    CLOSURE = "CLOSURE", _("During a Closure")
    ABSENCE = "ABSENCE", _("During the Barber's Absence")
    BARBER_LEFT = "BARBER_LEFT", _("The Barber has left")
    SERVICE_NOT_OFFERED = "SERVICE_NOT_OFFERED", _("The Barber no longer offers this Service")


class WrongShop(Exception):
    """A Barber, Service or Appointment of another Shop was passed in."""


class SlotTaken(Exception):
    """The time is not (or no longer) a Slot. ``nearest_slots`` are free times on the same day."""

    def __init__(self, nearest_slots):
        super().__init__("The time is not available.")
        self.nearest_slots = nearest_slots


class DoubleBooking(Exception):
    """Staff tried to overlap two non-Cancelled Appointments of one Barber."""


class CutoffPassed(Exception):
    """A Client tried to cancel or reschedule after the Cancellation Cutoff."""


class NotBooked(Exception):
    """Only a Booked Appointment can be cancelled or rescheduled (Client and staff alike)."""


class NotStarted(Exception):
    """An outcome can only be recorded for a Booked Appointment that has started."""


class CannotCorrect(Exception):
    """Only an outcome recorded on the same local day can be corrected."""


@dataclass
class StaffBooking:
    appointment: Appointment
    warnings: set


@dataclass(frozen=True)
class Terms:
    """What one Barber offers for one Service: the Service's defaults unless overridden."""

    offered: bool
    duration_minutes: int
    price: Decimal


@dataclass
class Facts:
    """What is known about one Barber on one local date, as (start, end) moments."""

    opening: list
    rota: list
    closures: list
    absences: list
    appointments: list  # non-Cancelled, ignoring the Appointment being moved


# --- Small pure functions -----------------------------------------------------------------------


def _utc(moment=None):
    """A moment in UTC (now if none is given). Arithmetic on an aware datetime in a time zone
    counts wall-clock time, so every moment is converted first: durations are real minutes.
    A naive datetime is no moment at all, so it is refused."""
    if moment is None:
        return timezone.now().astimezone(UTC)
    if timezone.is_naive(moment):
        raise ValueError("A naive datetime is not a moment; pass an aware datetime.")
    return moment.astimezone(UTC)


def _local_to_utc(day, clock, zone):
    return datetime.datetime.combine(day, clock, tzinfo=zone).astimezone(UTC)


def _day_bounds(day, zone):
    return _local_to_utc(day, datetime.time.min, zone), _local_to_utc(
        day + ONE_DAY, datetime.time.min, zone
    )


def _overlaps(first, second):
    return first[0] < second[1] and second[0] < first[1]


def _covers(outer, inner):
    return outer[0] <= inner[0] and inner[1] <= outer[1]


def _has_left(barber, day):
    return barber.leaving_date is not None and day >= barber.leaving_date


def _grid_starts(day, grid_minutes, zone):
    """Every start time of the local date on the Start-time Grid, as moments.

    A wall-clock time that does not exist (spring forward) is skipped. One that happens twice
    (fall back) is read as its first occurrence, so the second occurrence is never produced.
    """
    starts = []
    for minute in range(0, 24 * 60, grid_minutes):
        wall = datetime.datetime.combine(day, datetime.time(minute // 60, minute % 60))
        moment = wall.replace(tzinfo=zone).astimezone(UTC)
        if moment.astimezone(zone).replace(tzinfo=None) == wall:
            starts.append(moment)
    return starts


def _terms(service, override):
    if override is None:
        return Terms(True, service.default_duration_minutes, service.default_price)
    duration = override.duration_minutes
    price = override.price
    return Terms(
        override.offered,
        service.default_duration_minutes if duration is None else duration,
        service.default_price if price is None else price,
    )


def _is_double_booking(error):
    return getattr(error.__cause__, "sqlstate", None) == EXCLUSION_VIOLATION


def _nearest(slots, start):
    before = [slot for slot in slots if slot < start][-NEAREST_SLOTS_PER_SIDE:]
    after = [slot for slot in slots if slot > start][:NEAREST_SLOTS_PER_SIDE]
    return before + after


# --- Reading the Shop's data --------------------------------------------------------------------


def _zone(shop):
    return ZoneInfo(shop.time_zone)


def _check_same_shop(shop, *rows):
    for row in rows:
        if row is not None and row.shop_id != shop.pk:
            raise WrongShop(f"{type(row).__name__} {row.pk} belongs to another Shop.")


def _terms_by_barber(service, barbers):
    overrides = {o.barber_id: o for o in BarberServiceOverride.objects.filter(service=service)}
    return {barber.pk: _terms(service, overrides.get(barber.pk)) for barber in barbers}


def _rota_intervals(barber, day, zone):
    """The Barber's working intervals on the date, from the pattern in effect on it."""
    pattern = (
        RotaPattern.objects.filter(barber=barber, starts_on__lte=day).order_by("-starts_on").first()
    )
    if pattern is None:
        return []
    intervals = RotaInterval.objects.filter(pattern=pattern, weekday=day.weekday())
    return [
        (_local_to_utc(day, interval.start, zone), _local_to_utc(day, interval.end, zone))
        for interval in intervals
    ]


def _window(zone, day):
    day_start, day_end = _day_bounds(day, zone)
    return {"starts_at__lt": day_end + ONE_DAY, "ends_at__gt": day_start - ONE_DAY}


def _appointment_spans(zone, barber, day, exclude_pk=None):
    appointments = (
        Appointment.objects.filter(barber=barber, **_window(zone, day))
        .exclude(status=Appointment.Status.CANCELLED)
        .exclude(pk=exclude_pk)
    )
    return list(appointments.values_list("starts_at", "ends_at"))


def _load_facts(zone, barber, day, exclude_pk=None, with_appointments=True):
    # Closures, Absences and Appointments within a day of the date are read, which covers any
    # Service that starts on the date and runs past midnight.
    window = _window(zone, day)
    return Facts(
        opening=[
            (_local_to_utc(day, hours.opens, zone), _local_to_utc(day, hours.closes, zone))
            for hours in OpeningHours.objects.filter(weekday=day.weekday())
        ],
        rota=[] if _has_left(barber, day) else _rota_intervals(barber, day, zone),
        closures=list(Closure.objects.filter(**window).values_list("starts_at", "ends_at")),
        absences=list(
            Absence.objects.filter(barber=barber, **window).values_list("starts_at", "ends_at")
        ),
        appointments=(
            _appointment_spans(zone, barber, day, exclude_pk) if with_appointments else []
        ),
    )


def _rules_broken(shop, zone, terms, facts, start, now):
    """The online rules that an Appointment of this Barber starting at ``start`` would break.

    A plain overlap with another Appointment counts as BUFFER too; it only matters for Slots,
    because a Staff Entry that overlaps is refused as a double booking anyway.
    """
    end = start + datetime.timedelta(minutes=terms.duration_minutes)
    span = (start, end)
    local = start.astimezone(zone)
    buffer = datetime.timedelta(minutes=shop.buffer_minutes)
    padded = (start - buffer, end + buffer)
    last_day = now.astimezone(zone).date() + datetime.timedelta(days=shop.booking_horizon_days)

    broken = set()
    if local.minute % shop.slot_grid_minutes or local.second or local.microsecond:
        broken.add(Rule.GRID)
    if start < now + datetime.timedelta(minutes=shop.minimum_notice_minutes):
        broken.add(Rule.MINIMUM_NOTICE)
    if local.date() > last_day:
        broken.add(Rule.BOOKING_HORIZON)
    if not any(_covers(interval, span) for interval in facts.rota):
        broken.add(Rule.OUTSIDE_ROTA)
    if not any(_covers(interval, span) for interval in facts.opening):
        broken.add(Rule.OUTSIDE_OPENING_HOURS)
    if any(_overlaps(span, closure) for closure in facts.closures):
        broken.add(Rule.CLOSURE)
    if any(_overlaps(span, absence) for absence in facts.absences):
        broken.add(Rule.ABSENCE)
    if any(_overlaps(padded, appointment) for appointment in facts.appointments):
        broken.add(Rule.BUFFER)
    if not terms.offered:
        broken.add(Rule.NOT_OFFERED)
    return broken


# --- Slots --------------------------------------------------------------------------------------


def _barber_slots(shop, barber, service, terms, day, now, exclude_pk=None):
    if service.staff_entry_only or not terms.offered:
        return []
    zone = _zone(shop)
    facts = _load_facts(zone, barber, day, exclude_pk)
    if not facts.rota:
        return []
    return [
        start
        for start in _grid_starts(day, shop.slot_grid_minutes, zone)
        if not _rules_broken(shop, zone, terms, facts, start, now)
    ]


def _slots(shop, service, barbers, terms, day, now, exclude_pk=None):
    """The sorted union of the Slots of these Barbers. ``terms`` maps Barber pk to Terms."""
    found = set()
    for barber in barbers:
        found.update(_barber_slots(shop, barber, service, terms[barber.pk], day, now, exclude_pk))
    return sorted(found)


def slots(service, day, barber=None, now=None, ignoring=None):
    """Start times that can be booked online on a local date, for one Barber or any Barber.

    ``ignoring`` is an Appointment to leave out, as if it were not there: a Client moving their
    own Appointment is offered times that overlap it. Nothing is changed on it.
    """
    shop = require_current_shop()
    _check_same_shop(shop, service, barber, ignoring)
    barbers = [barber] if barber is not None else list(Barber.objects.all())
    terms = _terms_by_barber(service, barbers)
    exclude_pk = ignoring.pk if ignoring is not None else None
    return _slots(shop, service, barbers, terms, day, _utc(now), exclude_pk)


def price_range(service, now=None):
    """(lowest, highest) price among the Barbers who currently offer the Service."""
    shop = require_current_shop()
    _check_same_shop(shop, service)
    today = _utc(now).astimezone(_zone(shop)).date()
    barbers = [barber for barber in Barber.objects.all() if not _has_left(barber, today)]
    prices = [t.price for t in _terms_by_barber(service, barbers).values() if t.offered]
    if not prices:
        return service.default_price, service.default_price
    return min(prices), max(prices)


def offers(service, now=None):
    """[(Barber, Terms)] in Display Order for the Barbers who currently offer the Service."""
    shop = require_current_shop()
    _check_same_shop(shop, service)
    today = _utc(now).astimezone(_zone(shop)).date()
    barbers = [barber for barber in Barber.objects.all() if not _has_left(barber, today)]
    terms = _terms_by_barber(service, barbers)
    return [(barber, terms[barber.pk]) for barber in barbers if terms[barber.pk].offered]


# --- Creating Appointments ----------------------------------------------------------------------


def _lock_barber(barber):
    """Make writers of one Barber's Appointments take turns (call inside a transaction).

    The exclusion constraint alone is enough to refuse a double booking, but when two inserts
    conflict with each other Postgres can report a deadlock instead of a violation.
    """
    Barber.objects.select_for_update().get(pk=barber.pk)


def _buffer_clear(shop, barber, start, end, exclude_pk=None):
    """Whether no other non-Cancelled Appointment of the Barber lies within the Buffer of
    [start, end). Call after ``_lock_barber``, inside the transaction, so no other writer can
    slip an Appointment in between this check and the write."""
    zone = _zone(shop)
    buffer = datetime.timedelta(minutes=shop.buffer_minutes)
    padded = (start - buffer, end + buffer)
    day = start.astimezone(zone).date()
    return not any(
        _overlaps(padded, span) for span in _appointment_spans(zone, barber, day, exclude_pk)
    )


def _after_commit(hook, appointment, now):
    """Tell the Appointment's Client once the change is committed (clients spec, section 5).

    ``hook`` is the name of a function in ``barber.notifications.appointments``. Messages are
    best effort: whatever goes wrong here is logged and never undoes or fails the Appointment.
    """
    shop = require_current_shop()

    def run():
        from barber.notifications import appointments as notify

        try:
            with shop_context(shop):
                getattr(notify, hook)(appointment, now=now)
        except Exception:
            logger.exception("Could not send %s for Appointment %s.", hook, appointment.pk)

    transaction.on_commit(run)


def _create(barber, service, terms, start, source, note, client, now, buffer_of_shop=None):
    """Save a Booked Appointment, or return None if the database refuses it as a double booking.

    With ``buffer_of_shop`` (online bookings), None is also returned if, once the Barber is
    locked, the Shop's Buffer around another Appointment would be broken.
    """
    try:
        with transaction.atomic():
            _lock_barber(barber)
            end = start + datetime.timedelta(minutes=terms.duration_minutes)
            if buffer_of_shop is not None and not _buffer_clear(buffer_of_shop, barber, start, end):
                return None
            return Appointment.objects.create(
                barber=barber,
                service=service,
                starts_at=start,
                ends_at=end,
                duration_minutes=terms.duration_minutes,
                price=terms.price,
                status=Appointment.Status.BOOKED,
                source=source,
                note=note,
                client=client,
                language=client.language if client is not None else Client.Language.DE,
                booked_at=now,
            )
    except IntegrityError as error:
        if _is_double_booking(error):
            return None
        raise


def _booked_minutes(zone, day):
    """Barber pk -> minutes of non-Cancelled Appointments starting on the local date."""
    day_start, day_end = _day_bounds(day, zone)
    rows = (
        Appointment.objects.filter(starts_at__gte=day_start, starts_at__lt=day_end)
        .exclude(status=Appointment.Status.CANCELLED)
        .order_by()
        .values("barber")
        .annotate(total=Sum("duration_minutes"))
    )
    return {row["barber"]: row["total"] for row in rows}


def book_online(service, start, barber=None, *, now=None, note="", client=None):
    """A Client confirms a time. With no Barber, the Barber with the fewest booked minutes that
    day gets it, and the next one is tried if the first is taken at the last moment.

    Raises SlotTaken, with the nearest free times, if no Barber can take it.
    """
    shop = require_current_shop()
    _check_same_shop(shop, service, barber, client)
    now, start = _utc(now), _utc(start)
    zone = _zone(shop)
    day = start.astimezone(zone).date()
    barbers = [barber] if barber is not None else list(Barber.objects.all())
    terms = _terms_by_barber(service, barbers)

    free = [
        candidate
        for candidate in barbers
        if start in _barber_slots(shop, candidate, service, terms[candidate.pk], day, now)
    ]
    if barber is None:
        booked = _booked_minutes(zone, day)
        free.sort(key=lambda b: (booked.get(b.pk, 0), b.display_order, b.pk))
    for candidate in free:
        appointment = _create(
            candidate,
            service,
            terms[candidate.pk],
            start,
            Appointment.Source.ONLINE,
            note,
            client,
            now,
            buffer_of_shop=shop,
        )
        if appointment is not None:
            _after_commit("on_booked", appointment, now)
            return appointment
    raise SlotTaken(_nearest(_slots(shop, service, barbers, terms, day, now), start))


def _staff_warnings(shop, barber, terms, start, now, exclude_pk=None):
    zone = _zone(shop)
    facts = _load_facts(zone, barber, start.astimezone(zone).date(), exclude_pk)
    return _rules_broken(shop, zone, terms, facts, start, now)


def staff_warnings(service, barber, start, *, now, ignoring=None):
    """The warnings a Staff Entry would give, without saving anything (spec section 6).

    Raises DoubleBooking if the Barber has another non-Cancelled Appointment at that time, as
    ``book_by_staff`` would. ``ignoring`` is an Appointment being moved: it is left out, as if it
    were not there.
    """
    shop = require_current_shop()
    _check_same_shop(shop, service, barber, ignoring)
    now, start = _utc(now), _utc(start)
    terms = _terms_by_barber(service, [barber])[barber.pk]
    exclude_pk = None
    if ignoring is not None:  # being moved: it keeps the duration it was booked with
        exclude_pk = ignoring.pk
        terms = replace(terms, duration_minutes=ignoring.duration_minutes)
    span = (start, start + datetime.timedelta(minutes=terms.duration_minutes))
    zone = _zone(shop)
    day = start.astimezone(zone).date()
    if any(_overlaps(span, taken) for taken in _appointment_spans(zone, barber, day, exclude_pk)):
        raise DoubleBooking("The Barber already has an Appointment at that time.")
    return _staff_warnings(shop, barber, terms, start, now, exclude_pk)


def book_by_staff(service, barber, start, *, now=None, note="", client=None):
    """A Staff Entry. It may break any online rule (each is returned as a warning) but never
    double-books the Barber: that raises DoubleBooking."""
    shop = require_current_shop()
    _check_same_shop(shop, service, barber, client)
    now, start = _utc(now), _utc(start)
    terms = _terms_by_barber(service, [barber])[barber.pk]
    warnings = _staff_warnings(shop, barber, terms, start, now)
    appointment = _create(
        barber, service, terms, start, Appointment.Source.STAFF, note, client, now
    )
    if appointment is None:
        raise DoubleBooking("The Barber already has an Appointment at that time.")
    _after_commit("on_booked", appointment, now)
    return StaffBooking(appointment, warnings)


# --- Changing Appointments ----------------------------------------------------------------------


def client_may_change(appointment, now=None):
    """A Client may cancel or reschedule while now <= start - Cancellation Cutoff."""
    shop = require_current_shop()
    _check_same_shop(shop, appointment)
    cutoff = datetime.timedelta(hours=shop.cancellation_cutoff_hours)
    return _utc(now) <= _utc(appointment.starts_at) - cutoff


def cancel(appointment, *, by_staff, now=None):
    shop = require_current_shop()
    _check_same_shop(shop, appointment)
    now = _utc(now)
    if appointment.status != Appointment.Status.BOOKED:
        raise NotBooked("Only a Booked Appointment can be cancelled.")
    if not by_staff and not client_may_change(appointment, now):
        raise CutoffPassed("The Cancellation Cutoff has passed.")
    with transaction.atomic():
        _lock_booked(appointment, "Only a Booked Appointment can be cancelled.")
        appointment.status = Appointment.Status.CANCELLED
        appointment.save(update_fields=["status"])
    _after_commit("on_cancelled", appointment, now)


def _lock_booked(appointment, message):
    """Lock the Appointment's row and re-read its status, so a stale copy cannot act on it."""
    status = (
        Appointment.objects.select_for_update()
        .values_list("status", flat=True)
        .get(pk=appointment.pk)
    )
    if status != Appointment.Status.BOOKED:
        raise NotBooked(message)


def reschedule(appointment, new_start, *, by_staff, now=None):
    """Move the same Appointment (same Barber, same duration) to a new start.

    A Client's new time is checked like a new online booking (SlotTaken if not free); staff get
    the broken rules back as a set of warnings, and DoubleBooking if the time is occupied. Either
    way the Appointment's own current time is ignored.
    """
    shop = require_current_shop()
    _check_same_shop(shop, appointment)
    now, new_start = _utc(now), _utc(new_start)
    if appointment.status != Appointment.Status.BOOKED:
        raise NotBooked("Only a Booked Appointment can be rescheduled.")
    if not by_staff and not client_may_change(appointment, now):
        raise CutoffPassed("The Cancellation Cutoff has passed.")

    barber, service = appointment.barber, appointment.service
    terms = replace(
        _terms_by_barber(service, [barber])[barber.pk],
        duration_minutes=appointment.duration_minutes,
    )
    day = new_start.astimezone(_zone(shop)).date()

    def slot_taken():
        free = _slots(shop, service, [barber], {barber.pk: terms}, day, now, appointment.pk)
        return SlotTaken(_nearest(free, new_start))

    warnings = set()
    if by_staff:
        warnings = _staff_warnings(shop, barber, terms, new_start, now, appointment.pk)
    elif new_start not in _barber_slots(shop, barber, service, terms, day, now, appointment.pk):
        raise slot_taken()

    old_times = appointment.starts_at, appointment.ends_at, appointment.booked_at
    appointment.starts_at = new_start
    appointment.ends_at = new_start + datetime.timedelta(minutes=terms.duration_minutes)
    # The last change: the 24-hour rule for a Reminder counts from it (clients spec, section 5).
    appointment.booked_at = now
    try:
        with transaction.atomic():
            _lock_barber(barber)
            try:
                _lock_booked(appointment, "Only a Booked Appointment can be rescheduled.")
            except NotBooked:
                appointment.starts_at, appointment.ends_at, appointment.booked_at = old_times
                raise
            if not by_staff and not _buffer_clear(
                shop, barber, new_start, appointment.ends_at, appointment.pk
            ):
                appointment.starts_at, appointment.ends_at, appointment.booked_at = old_times
                raise slot_taken()
            appointment.save(update_fields=["starts_at", "ends_at", "booked_at"])
        _after_commit("on_rescheduled", appointment, now)
    except IntegrityError as error:
        appointment.starts_at, appointment.ends_at, appointment.booked_at = old_times
        if not _is_double_booking(error):
            raise
        if by_staff:
            raise DoubleBooking("The Barber already has an Appointment at that time.") from error
        raise slot_taken() from error
    return warnings if by_staff else None


# --- Appointments that no longer fit ------------------------------------------------------------


def affected_appointments(now=None):
    """{Appointment: {Reason}} for every future non-Cancelled Appointment that no longer fits.

    "Future" means it has not started yet: an Appointment starting exactly at ``now`` is included.
    Nothing is changed; the Shop decides what to do (spec section 8).
    """
    shop = require_current_shop()
    zone = _zone(shop)
    appointments = (
        Appointment.objects.filter(starts_at__gte=_utc(now))
        .exclude(status=Appointment.Status.CANCELLED)
        .select_related("barber", "service")
    )
    not_offered = set(
        BarberServiceOverride.objects.filter(offered=False).values_list("barber", "service")
    )
    facts_cache = {}
    affected = {}
    for appointment in appointments:
        barber = appointment.barber
        day = appointment.starts_at.astimezone(zone).date()
        if (barber.pk, day) not in facts_cache:
            facts_cache[barber.pk, day] = _load_facts(zone, barber, day, with_appointments=False)
        facts = facts_cache[barber.pk, day]
        span = (appointment.starts_at, appointment.ends_at)

        reasons = set()
        if _has_left(barber, day):
            reasons.add(Reason.BARBER_LEFT)
        elif not any(_covers(interval, span) for interval in facts.rota):
            reasons.add(Reason.OUTSIDE_ROTA)
        if not any(_covers(interval, span) for interval in facts.opening):
            reasons.add(Reason.OUTSIDE_OPENING_HOURS)
        if any(_overlaps(span, closure) for closure in facts.closures):
            reasons.add(Reason.CLOSURE)
        if any(_overlaps(span, absence) for absence in facts.absences):
            reasons.add(Reason.ABSENCE)
        if (barber.pk, appointment.service_id) in not_offered:
            reasons.add(Reason.SERVICE_NOT_OFFERED)
        if reasons:
            affected[appointment] = reasons
    return affected


# --- Outcomes -----------------------------------------------------------------------------------


def _locked_row(appointment):
    """The Appointment's current row, locked until the end of the transaction."""
    return Appointment.objects.select_for_update().get(pk=appointment.pk)


def record_outcome(appointment, outcome, *, now):
    """Mark a Booked Appointment that has started as Completed or No-show.

    Raises NotStarted before its start time and NotBooked if it is not Booked (it is Cancelled or
    already has an outcome; use ``correct_outcome`` for that).
    """
    shop = require_current_shop()
    _check_same_shop(shop, appointment)
    now = _utc(now)
    if outcome not in (Appointment.Status.COMPLETED, Appointment.Status.NO_SHOW):
        raise ValueError("An outcome is Completed or No-show.")
    with transaction.atomic():
        fresh = _locked_row(appointment)
        if fresh.status != Appointment.Status.BOOKED:
            raise NotBooked("Only a Booked Appointment can get an outcome.")
        if fresh.starts_at > now:
            raise NotStarted("The Appointment has not started yet.")
        fresh.status, fresh.outcome_at = outcome, now
        fresh.save(update_fields=["status", "outcome_at"])
    appointment.status, appointment.outcome_at = fresh.status, fresh.outcome_at


def _can_correct(appointment, now, zone):
    has_outcome = appointment.status in (Appointment.Status.COMPLETED, Appointment.Status.NO_SHOW)
    return (
        has_outcome
        and appointment.outcome_at is not None
        and appointment.outcome_at.astimezone(zone).date() == now.astimezone(zone).date()
    )


def may_correct_outcome(appointment, now):
    """Whether the Appointment has an outcome that was recorded on the same local day as ``now``."""
    shop = require_current_shop()
    _check_same_shop(shop, appointment)
    return _can_correct(appointment, _utc(now), _zone(shop))


def correct_outcome(appointment, outcome, *, now):
    """Change an outcome to Completed, No-show or back to Booked, on the day it was recorded
    (the Shop's local day). Raises CannotCorrect otherwise."""
    shop = require_current_shop()
    _check_same_shop(shop, appointment)
    now = _utc(now)
    allowed = (Appointment.Status.COMPLETED, Appointment.Status.NO_SHOW, Appointment.Status.BOOKED)
    if outcome not in allowed:
        raise ValueError("An outcome is Completed, No-show or Booked.")
    with transaction.atomic():
        fresh = _locked_row(appointment)
        if not _can_correct(fresh, now, _zone(shop)):
            raise CannotCorrect("Only an outcome recorded today can be corrected.")
        fresh.status = outcome
        fresh.outcome_at = None if outcome == Appointment.Status.BOOKED else now
        fresh.save(update_fields=["status", "outcome_at"])
    appointment.status, appointment.outcome_at = fresh.status, fresh.outcome_at


def needs_outcome(*, now):
    """Booked Appointments that ended before ``now``, oldest first."""
    now = _utc(now)
    return list(
        Appointment.objects.filter(status=Appointment.Status.BOOKED, ends_at__lt=now)
        .select_related("barber", "service", "client")
        .order_by("starts_at", "pk")
    )


# --- The day on the Counter Screen --------------------------------------------------------------


@dataclass
class BarberDay:
    """One Barber's column: Rota intervals as local (start, end) datetimes, the Closures and
    Absences touching the day, the non-Cancelled Appointments by start and the Walk-in In the
    Chair."""

    barber: Barber
    intervals: list
    closures: list
    absences: list
    appointments: list
    in_the_chair: WalkIn | None


def day_view(day, *, now):
    """One column per Barber who works the local date or has Appointments or Walk-ins on it, in
    Display Order. A Barber who has left is shown only if something is booked or added that day."""
    _utc(now)  # refuses a naive moment, like every other function here
    shop = require_current_shop()
    zone = _zone(shop)
    day_start, day_end = _day_bounds(day, zone)

    closures = list(Closure.objects.filter(starts_at__lt=day_end, ends_at__gt=day_start))
    absences = list(Absence.objects.filter(starts_at__lt=day_end, ends_at__gt=day_start))
    appointments = list(
        Appointment.objects.filter(starts_at__gte=day_start, starts_at__lt=day_end)
        .exclude(status=Appointment.Status.CANCELLED)
        .select_related("service", "client")
        .order_by("starts_at", "pk")
    )
    walk_ins = list(
        WalkIn.objects.filter(
            Q(added_at__gte=day_start, added_at__lt=day_end)
            | Q(started_at__gte=day_start, started_at__lt=day_end)
        )
    )

    columns = []
    for barber in Barber.objects.order_by("display_order", "pk"):
        own = [a for a in appointments if a.barber_id == barber.pk]
        own_walk_ins = [w for w in walk_ins if w.barber_id == barber.pk]
        rota = [] if _has_left(barber, day) else _rota_intervals(barber, day, zone)
        if not (rota or own or own_walk_ins):
            continue
        in_the_chair = next(
            (
                w
                for w in own_walk_ins
                if w.status == WalkIn.Status.IN_THE_CHAIR
                and w.started_at is not None
                and day_start <= w.started_at < day_end
            ),
            None,
        )
        columns.append(
            BarberDay(
                barber=barber,
                intervals=[(start.astimezone(zone), end.astimezone(zone)) for start, end in rota],
                closures=closures,
                absences=[a for a in absences if a.barber_id == barber.pk],
                appointments=own,
                in_the_chair=in_the_chair,
            )
        )
    return columns
