"""Double booking is impossible, even when requests race (spec sections 6 and 7; examples 18, 19).

Two non-Cancelled Appointments of the same Barber may never overlap in service time
``[start, end)``. The database enforces it, so these tests also go through the ORM directly,
and the races use real threads against a real committed database.
"""

import pytest
from django.db import IntegrityError, transaction

from barber.booking.tests.factories import make_appointment
from barber.booking.tests.helpers import NOW, at, av, booking, hhmm, run_together


def refused_by_the_database(barber, service, start, **kwargs):
    with pytest.raises(IntegrityError), transaction.atomic():
        make_appointment(barber, service, start, **kwargs)


# --- The database rule, tested with direct saves ------------------------------------------------


def test_the_database_refuses_an_overlapping_appointment_for_the_same_barber(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    refused_by_the_database(shop.ali, shop.skin_fade, at("10:15"))

    assert booking.Appointment.objects.count() == 1


def test_the_database_refuses_an_appointment_at_exactly_the_same_time(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    refused_by_the_database(shop.ali, shop.skin_fade, at("10:00"))


def test_the_database_refuses_an_appointment_that_swallows_an_existing_one(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:30"))

    refused_by_the_database(shop.ali, shop.colour, at("10:00"), duration=90)


def test_the_database_refuses_an_appointment_inside_a_longer_one(shop):
    make_appointment(shop.ali, shop.colour, at("10:00"), duration=90)

    refused_by_the_database(shop.ali, shop.skin_fade, at("10:30"))


def test_the_database_accepts_an_appointment_starting_exactly_when_another_ends(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    make_appointment(shop.ali, shop.skin_fade, at("10:30"))

    assert booking.Appointment.objects.count() == 2


def test_the_database_accepts_an_appointment_ending_exactly_when_another_starts(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    make_appointment(shop.ali, shop.skin_fade, at("09:30"))

    assert booking.Appointment.objects.count() == 2


def test_the_database_allows_the_same_time_for_two_different_barbers(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    make_appointment(shop.ben, shop.skin_fade, at("10:00"), duration=45)

    assert booking.Appointment.objects.count() == 2


def test_the_database_does_not_count_the_buffer_as_part_of_an_appointment(shop):
    shop.configure(buffer_minutes=15)
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    make_appointment(shop.ali, shop.skin_fade, at("10:30"))

    assert booking.Appointment.objects.count() == 2


def test_a_cancelled_appointment_never_blocks_another_one(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"), status="CANCELLED")

    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert booking.Appointment.objects.count() == 2


def test_cancelled_appointments_may_overlap_each_other(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"), status="CANCELLED")
    make_appointment(shop.ali, shop.skin_fade, at("10:00"), status="CANCELLED")

    assert booking.Appointment.objects.count() == 2


@pytest.mark.parametrize("status", ["COMPLETED", "NO_SHOW"])
def test_completed_and_no_show_appointments_block_overlapping_ones(shop, status):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"), status=status)

    refused_by_the_database(shop.ali, shop.skin_fade, at("10:00"))


def test_the_database_refuses_to_revive_a_cancelled_appointment_whose_time_was_retaken(shop):
    cancelled = make_appointment(shop.ali, shop.skin_fade, at("10:00"), status="CANCELLED")
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    cancelled.status = booking.Appointment.Status.BOOKED
    with pytest.raises(IntegrityError), transaction.atomic():
        cancelled.save()


def test_the_database_refuses_moving_an_appointment_onto_another_by_a_plain_save(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    other = make_appointment(shop.ali, shop.skin_fade, at("11:00"))

    other.starts_at = at("10:15")
    other.ends_at = at("10:45")
    with pytest.raises(IntegrityError), transaction.atomic():
        other.save()


# --- The staff path never leaks the database error ----------------------------------------------


def test_staff_entry_onto_an_occupied_time_raises_double_booking_not_integrity_error(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    with pytest.raises(av.DoubleBooking):
        av.book_by_staff(shop.skin_fade, shop.ali, at("10:15"), now=NOW)


# --- Races (example 19) -------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_two_clients_confirming_the_same_slot_at_once_get_exactly_one_appointment(shop):
    """Example 19: one succeeds, the other is told the time was just taken."""

    def confirm():
        return av.book_online(shop.skin_fade, at("10:00"), barber=shop.ali, now=NOW)

    first, second = run_together(shop.shop, [confirm, confirm])

    winners = [r for r in (first, second) if isinstance(r, booking.Appointment)]
    losers = [r for r in (first, second) if isinstance(r, av.SlotTaken)]
    assert (len(winners), len(losers)) == (1, 1), (first, second)
    assert booking.Appointment.objects.filter(barber=shop.ali).count() == 1


@pytest.mark.django_db(transaction=True)
def test_the_client_who_loses_the_race_is_shown_the_nearest_free_slots(shop):
    def confirm():
        return av.book_online(shop.skin_fade, at("10:00"), barber=shop.ali, now=NOW)

    results = run_together(shop.shop, [confirm, confirm])

    (loser,) = [r for r in results if isinstance(r, av.SlotTaken)]
    assert hhmm(loser.nearest_slots) == ["10:30", "10:45", "11:00"]


@pytest.mark.django_db(transaction=True)
def test_five_clients_confirming_the_same_slot_at_once_get_exactly_one_appointment(shop):
    def confirm():
        return av.book_online(shop.skin_fade, at("10:00"), barber=shop.ali, now=NOW)

    results = run_together(shop.shop, [confirm] * 5)

    assert sum(isinstance(r, booking.Appointment) for r in results) == 1, results
    assert sum(isinstance(r, av.SlotTaken) for r in results) == 4, results
    assert booking.Appointment.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_clients_confirming_overlapping_but_different_start_times_still_get_only_one(shop):
    def at_10_00():
        return av.book_online(shop.skin_fade, at("10:00"), barber=shop.ali, now=NOW)

    def at_10_15():
        return av.book_online(shop.skin_fade, at("10:15"), barber=shop.ali, now=NOW)

    results = run_together(shop.shop, [at_10_00, at_10_15])

    assert sum(isinstance(r, booking.Appointment) for r in results) == 1, results
    assert sum(isinstance(r, av.SlotTaken) for r in results) == 1, results


@pytest.mark.django_db(transaction=True)
def test_two_staff_members_booking_the_same_time_at_once_get_one_appointment_and_one_refusal(shop):
    def enter():
        return av.book_by_staff(shop.skin_fade, shop.ali, at("10:00"), now=NOW)

    results = run_together(shop.shop, [enter, enter])

    assert sum(hasattr(r, "appointment") for r in results) == 1, results  # a Staff Entry
    assert sum(isinstance(r, av.DoubleBooking) for r in results) == 1, results
    assert booking.Appointment.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_a_client_and_a_staff_member_racing_for_the_same_time_get_one_appointment(shop):
    def client():
        return av.book_online(shop.skin_fade, at("10:00"), barber=shop.ali, now=NOW)

    def staff():
        return av.book_by_staff(shop.skin_fade, shop.ali, at("10:00"), now=NOW)

    client_result, staff_result = run_together(shop.shop, [client, staff])

    assert not [r for r in (client_result, staff_result) if isinstance(r, IntegrityError)], (
        client_result,
        staff_result,
    )
    assert booking.Appointment.objects.filter(barber=shop.ali).count() == 1
    client_won = isinstance(client_result, booking.Appointment)
    staff_won = hasattr(staff_result, "appointment")
    assert client_won != staff_won, (client_result, staff_result)  # exactly one winner
    if client_won:
        assert isinstance(staff_result, av.DoubleBooking), staff_result
        assert booking.Appointment.objects.get(barber=shop.ali).source == (
            booking.Appointment.Source.ONLINE
        )
    else:
        assert isinstance(client_result, av.SlotTaken), client_result
        assert booking.Appointment.objects.get(barber=shop.ali).source == (
            booking.Appointment.Source.STAFF
        )


@pytest.mark.django_db(transaction=True)
def test_any_barber_confirmations_at_once_fill_both_barbers_and_refuse_the_third_client(shop):
    """Ali and Ben are both free at 10:00: two of three simultaneous Clients get one each,
    never the same Barber, and the third hears the time was just taken."""

    def confirm():
        return av.book_online(shop.skin_fade, at("10:00"), now=NOW)

    results = run_together(shop.shop, [confirm] * 3)

    appointments = [r for r in results if isinstance(r, booking.Appointment)]
    assert len(appointments) == 2, results
    assert {a.barber for a in appointments} == {shop.ali, shop.ben}
    assert sum(isinstance(r, av.SlotTaken) for r in results) == 1, results


# --- Any-Barber races: the retry with the next Barber (decision of 3 Dec 2026) -------------------


@pytest.mark.django_db(transaction=True)
def test_an_any_barber_client_racing_a_client_who_chose_ali_still_gets_an_appointment(shop):
    """Whoever reaches Ali first keeps him. The any-Barber Client is never sent away while Ben is
    free: if Ali is taken at confirmation, the Appointment goes to Ben."""

    def chose_ali():
        return av.book_online(shop.skin_fade, at("10:00"), barber=shop.ali, now=NOW)

    def any_barber():
        return av.book_online(shop.skin_fade, at("10:00"), now=NOW)

    chose, any_one = run_together(shop.shop, [chose_ali, any_barber])

    assert isinstance(any_one, booking.Appointment), any_one
    if isinstance(chose, booking.Appointment):
        assert (chose.barber, any_one.barber) == (shop.ali, shop.ben)
    else:
        assert isinstance(chose, av.SlotTaken), chose
        assert any_one.barber == shop.ali
    expected_total = 2 if isinstance(chose, booking.Appointment) else 1
    assert booking.Appointment.objects.count() == expected_total


@pytest.mark.django_db(transaction=True)
def test_an_any_barber_client_racing_a_staff_entry_for_ali_still_gets_an_appointment(shop):
    """The staff entry for Ali either wins (the Client then gets Ben) or is refused as a double
    booking (Ali already went to the Client). It is never retried with Ben."""

    def staff():
        return av.book_by_staff(shop.skin_fade, shop.ali, at("10:00"), now=NOW)

    def any_barber():
        return av.book_online(shop.skin_fade, at("10:00"), now=NOW)

    staff_result, any_one = run_together(shop.shop, [staff, any_barber])

    assert isinstance(any_one, booking.Appointment), any_one
    if hasattr(staff_result, "appointment"):
        assert (staff_result.appointment.barber, any_one.barber) == (shop.ali, shop.ben)
    else:
        assert isinstance(staff_result, av.DoubleBooking), staff_result
        assert any_one.barber == shop.ali
        assert not booking.Appointment.objects.filter(barber=shop.ben).exists()


# --- Rescheduling races -------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_two_clients_moving_different_appointments_into_the_same_slot_leave_exactly_one_there(
    shop,
):
    first = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    second = make_appointment(shop.ali, shop.skin_fade, at("11:00"))

    def move(appointment):
        return lambda: av.reschedule(appointment, at("12:00"), by_staff=False, now=NOW)

    results = run_together(shop.shop, [move(first), move(second)])

    assert sum(isinstance(r, av.SlotTaken) for r in results) == 1, results
    assert not [r for r in results if isinstance(r, IntegrityError)], results
    assert booking.Appointment.objects.filter(starts_at=at("12:00")).count() == 1
    assert booking.Appointment.objects.count() == 2
    first.refresh_from_db()
    second.refresh_from_db()
    originals = {first.pk: at("10:00"), second.pk: at("11:00")}
    stayed = [a for a in (first, second) if a.starts_at != at("12:00")]
    assert len(stayed) == 1
    assert stayed[0].starts_at == originals[stayed[0].pk]  # the loser is untouched


# --- The Buffer holds under concurrency (decision of 3 Dec 2026) ---------------------------------


@pytest.mark.django_db(transaction=True)
def test_two_clients_confirming_times_closer_than_the_buffer_get_only_one_appointment(shop):
    """Buffer 5: Ali at 10:00 (ends 10:30) and at 10:30 may never both be booked online."""
    shop.configure(buffer_minutes=5)

    def at_10_00():
        return av.book_online(shop.skin_fade, at("10:00"), barber=shop.ali, now=NOW)

    def at_10_30():
        return av.book_online(shop.skin_fade, at("10:30"), barber=shop.ali, now=NOW)

    results = run_together(shop.shop, [at_10_00, at_10_30])

    assert sum(isinstance(r, booking.Appointment) for r in results) == 1, results
    assert sum(isinstance(r, av.SlotTaken) for r in results) == 1, results
    assert booking.Appointment.objects.filter(barber=shop.ali).count() == 1


@pytest.mark.django_db(transaction=True)
def test_two_clients_confirming_times_exactly_one_buffer_apart_both_get_an_appointment(shop):
    """Boundary: 10:00 ends 10:30, so 10:35 leaves exactly the 5 minute Buffer (grid 5)."""
    shop.configure(buffer_minutes=5, slot_grid_minutes=5)

    def first():
        return av.book_online(shop.skin_fade, at("10:00"), barber=shop.ali, now=NOW)

    def second():
        return av.book_online(shop.skin_fade, at("10:35"), barber=shop.ali, now=NOW)

    results = run_together(shop.shop, [first, second])

    assert all(isinstance(r, booking.Appointment) for r in results), results


@pytest.mark.django_db(transaction=True)
def test_two_clients_moving_appointments_to_times_closer_than_the_buffer_leave_only_one_moved(
    shop,
):
    shop.configure(buffer_minutes=5)
    first = make_appointment(shop.ali, shop.skin_fade, at("14:00"))
    second = make_appointment(shop.ali, shop.skin_fade, at("16:00"))

    def move(appointment, to):
        return lambda: av.reschedule(appointment, at(to), by_staff=False, now=NOW)

    results = run_together(shop.shop, [move(first, "10:00"), move(second, "10:30")])

    assert sum(isinstance(r, av.SlotTaken) for r in results) == 1, results
    assert not [r for r in results if isinstance(r, IntegrityError)], results
    first.refresh_from_db()
    second.refresh_from_db()
    moved = [a for a in (first, second) if a.starts_at in (at("10:00"), at("10:30"))]
    assert len(moved) == 1
