"""A naive datetime has no time zone, so it is no moment at all: every booking function that is
given one refuses it with ValueError rather than guessing (spec: times are exact moments).

The Shop is Europe/Berlin; a naive 10:00 could be read as Berlin, UTC or the server's zone.
"""

import datetime

import pytest

from barber.booking.tests.factories import make_appointment
from barber.booking.tests.helpers import MON, NOW, at, av, booking

NAIVE_START = datetime.datetime(2027, 3, 8, 10, 0)
NAIVE_NOW = datetime.datetime(2027, 3, 1, 8, 0)
BY = [False, True]
BY_IDS = ["by_client", "by_staff"]


def count():
    return booking.Appointment.objects.count()


# --- A naive ``now`` ------------------------------------------------------------------------------


def test_asking_for_slots_with_a_naive_now_is_refused(shop):
    with pytest.raises(ValueError):
        av.slots(shop.skin_fade, MON, barber=shop.ali, now=NAIVE_NOW)


def test_asking_for_a_price_range_with_a_naive_now_is_refused(shop):
    with pytest.raises(ValueError):
        av.price_range(shop.skin_fade, now=NAIVE_NOW)


def test_confirming_online_with_a_naive_now_is_refused_and_books_nothing(shop):
    with pytest.raises(ValueError):
        av.book_online(shop.skin_fade, at("10:00"), barber=shop.ali, now=NAIVE_NOW)

    assert count() == 0


def test_a_staff_entry_with_a_naive_now_is_refused_and_books_nothing(shop):
    with pytest.raises(ValueError):
        av.book_by_staff(shop.skin_fade, shop.ali, at("10:00"), now=NAIVE_NOW)

    assert count() == 0


def test_checking_the_cancellation_cutoff_with_a_naive_now_is_refused(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    with pytest.raises(ValueError):
        av.client_may_change(appointment, now=NAIVE_NOW)


def test_a_client_cancelling_with_a_naive_now_is_refused_and_changes_nothing(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    with pytest.raises(ValueError):
        av.cancel(appointment, by_staff=False, now=NAIVE_NOW)

    appointment.refresh_from_db()
    assert appointment.status == booking.Appointment.Status.BOOKED


@pytest.mark.parametrize("by_staff", BY, ids=BY_IDS)
def test_rescheduling_with_a_naive_now_is_refused_and_changes_nothing(shop, by_staff):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    with pytest.raises(ValueError):
        av.reschedule(appointment, at("12:00"), by_staff=by_staff, now=NAIVE_NOW)

    appointment.refresh_from_db()
    assert appointment.starts_at == at("10:00")


def test_listing_affected_appointments_with_a_naive_now_is_refused(shop):
    with pytest.raises(ValueError):
        av.affected_appointments(now=NAIVE_NOW)


# --- A naive start time ---------------------------------------------------------------------------


@pytest.mark.parametrize("barber_choice", ["ali", None], ids=["chosen_barber", "any_barber"])
def test_confirming_online_a_naive_start_is_refused_and_books_nothing(shop, barber_choice):
    barber = getattr(shop, barber_choice) if barber_choice else None

    with pytest.raises(ValueError):
        av.book_online(shop.skin_fade, NAIVE_START, barber=barber, now=NOW)

    assert count() == 0


def test_a_staff_entry_with_a_naive_start_is_refused_and_books_nothing(shop):
    with pytest.raises(ValueError):
        av.book_by_staff(shop.skin_fade, shop.ali, NAIVE_START, now=NOW)

    assert count() == 0


@pytest.mark.parametrize("by_staff", BY, ids=BY_IDS)
def test_rescheduling_to_a_naive_start_is_refused_and_changes_nothing(shop, by_staff):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    with pytest.raises(ValueError):
        av.reschedule(appointment, NAIVE_START.replace(hour=12), by_staff=by_staff, now=NOW)

    appointment.refresh_from_db()
    assert (appointment.starts_at, appointment.ends_at) == (at("10:00"), at("10:30"))
