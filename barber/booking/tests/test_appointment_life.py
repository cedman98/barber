"""The life of an Appointment (spec section 7; examples 20 to 25): online confirmation, Cancelled,
rescheduling, and the Cancellation Cutoff.

Unless a test says otherwise, now is Mon 2027-03-01 08:00 and Ali's skin fade is the subject.
"""

import datetime
from decimal import Decimal

import pytest

from barber.booking.tests.factories import make_appointment
from barber.booking.tests.helpers import (
    BERLIN,
    MON,
    NOW,
    SAT,
    TUE,
    UTC,
    at,
    av,
    booking,
    hhmm,
    local,
    rule_names,
)

CANCELLED = "CANCELLED"


def status_of(appointment):
    appointment.refresh_from_db()
    return appointment.status


def start_of(appointment):
    appointment.refresh_from_db()
    return appointment.starts_at


# --- Online creation ----------------------------------------------------------------------------


def test_confirming_a_free_slot_creates_a_booked_online_appointment(shop):
    appointment = av.book_online(shop.skin_fade, at("10:00"), barber=shop.ali, now=NOW)

    assert appointment.status == booking.Appointment.Status.BOOKED
    assert appointment.source == booking.Appointment.Source.ONLINE
    assert (appointment.barber, appointment.service) == (shop.ali, shop.skin_fade)
    assert (appointment.starts_at, appointment.ends_at) == (at("10:00"), at("10:30"))


def test_the_appointment_note_is_stored_with_the_online_appointment(shop):
    appointment = av.book_online(
        shop.skin_fade, at("10:00"), barber=shop.ali, now=NOW, note="Short on the sides please"
    )

    assert appointment.note == "Short on the sides please"


def test_the_price_and_duration_are_copied_from_the_barbers_values_at_confirmation_time(shop):
    appointment = av.book_online(shop.skin_fade, at("10:00"), barber=shop.ben, now=NOW)

    assert (appointment.duration_minutes, appointment.price) == (45, Decimal("30.00"))
    assert appointment.ends_at == at("10:45")


def test_later_price_changes_do_not_touch_an_existing_appointment(shop):
    appointment = av.book_online(shop.skin_fade, at("10:00"), barber=shop.ali, now=NOW)
    shop.skin_fade.default_price = Decimal("99.00")
    shop.skin_fade.save()

    appointment.refresh_from_db()

    assert appointment.price == Decimal("25.00")


def test_a_booked_slot_is_no_longer_offered_online(shop):
    av.book_online(shop.skin_fade, at("10:00"), barber=shop.ali, now=NOW)

    assert "10:00" not in hhmm(av.slots(shop.skin_fade, MON, barber=shop.ali, now=NOW))


def test_confirming_a_slot_that_was_just_taken_creates_nothing_and_raises_slot_taken(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    with pytest.raises(av.SlotTaken):
        av.book_online(shop.skin_fade, at("10:00"), barber=shop.ali, now=NOW)

    assert booking.Appointment.objects.count() == 1


def test_a_chosen_barber_stays_taken_even_though_another_barber_is_free(shop):
    """Ben is free at 10:00, but the Client chose Ali: SlotTaken, and the nearest Slots offered
    are Ali's only (Ben's 09:00 and 09:15 are not among them)."""
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    with pytest.raises(av.SlotTaken) as caught:
        av.book_online(shop.skin_fade, at("10:00"), barber=shop.ali, now=NOW)

    assert hhmm(caught.value.nearest_slots) == ["10:30", "10:45", "11:00"]
    assert booking.Appointment.objects.count() == 1


def test_confirming_a_time_that_is_not_a_slot_creates_nothing(shop):
    """13:45 would run into Ali's break. (The spec only says "no longer free"; see SPEC GAPS.)"""
    with pytest.raises(av.SlotTaken):
        av.book_online(shop.skin_fade, at("13:45"), barber=shop.ali, now=NOW)

    assert booking.Appointment.objects.count() == 0


def test_a_staff_entry_only_service_cannot_be_confirmed_online(shop):
    with pytest.raises(av.SlotTaken):
        av.book_online(shop.colour, at("10:00"), barber=shop.ali, now=NOW)

    assert booking.Appointment.objects.count() == 0


def test_confirming_a_time_off_the_start_time_grid_raises_slot_taken_with_the_nearest_slots(shop):
    """10:10 was never a Slot. Ali's day starts at 10:00, so 10:00 is the only Slot before it,
    and the next three Slots after it are 10:15, 10:30 and 10:45."""
    with pytest.raises(av.SlotTaken) as caught:
        av.book_online(shop.skin_fade, at("10:10"), barber=shop.ali, now=NOW)

    assert hhmm(caught.value.nearest_slots) == ["10:00", "10:15", "10:30", "10:45"]
    assert booking.Appointment.objects.count() == 0


def test_confirming_a_time_inside_the_barbers_break_raises_slot_taken_with_the_nearest_slots(shop):
    """Ali's break is 14:00-15:00."""
    with pytest.raises(av.SlotTaken) as caught:
        av.book_online(shop.skin_fade, at("14:15"), barber=shop.ali, now=NOW)

    assert hhmm(caught.value.nearest_slots) == [
        "13:00",
        "13:15",
        "13:30",
        "15:00",
        "15:15",
        "15:30",
    ]


def test_confirming_a_time_inside_minimum_notice_raises_slot_taken_with_the_nearest_slots(shop):
    """Now is 10:00, so the earliest Slot is 11:00."""
    with pytest.raises(av.SlotTaken) as caught:
        av.book_online(shop.skin_fade, at("10:30"), barber=shop.ali, now=at("10:00"))

    assert hhmm(caught.value.nearest_slots) == ["11:00", "11:15", "11:30"]


def test_confirming_a_staff_entry_only_service_raises_slot_taken_with_no_nearest_slots(shop):
    """Colour has no online Slots at all, so there is nothing to suggest."""
    with pytest.raises(av.SlotTaken) as caught:
        av.book_online(shop.colour, at("10:00"), barber=shop.ali, now=NOW)

    assert caught.value.nearest_slots == []


def test_confirming_a_staff_entry_only_service_with_any_barber_raises_slot_taken(shop):
    with pytest.raises(av.SlotTaken) as caught:
        av.book_online(shop.colour, at("10:00"), now=NOW)

    assert caught.value.nearest_slots == []
    assert booking.Appointment.objects.count() == 0


def test_the_slot_is_rechecked_against_minimum_notice_at_confirmation(shop):
    with pytest.raises(av.SlotTaken):
        av.book_online(shop.skin_fade, at("10:30"), barber=shop.ali, now=at("10:00"))


# --- The nearest free Slots after "just taken" --------------------------------------------------


def nearest_after_conflict(shop, taken, barber, appointments):
    for barber_with_appointment, start, duration in appointments:
        make_appointment(barber_with_appointment, shop.skin_fade, start, duration=duration)
    with pytest.raises(av.SlotTaken) as caught:
        av.book_online(shop.skin_fade, taken, barber=barber, now=NOW)
    return caught.value.nearest_slots


def test_just_taken_offers_up_to_three_free_slots_before_and_three_after(shop):
    nearest = nearest_after_conflict(shop, at("12:00"), shop.ali, [(shop.ali, at("12:00"), 30)])

    # 11:45 would run into the 12:00 Appointment; 12:15 starts inside it.
    assert hhmm(nearest) == ["11:00", "11:15", "11:30", "12:30", "12:45", "13:00"]


def test_just_taken_nearest_slots_are_sorted_aware_and_never_the_taken_time(shop):
    nearest = nearest_after_conflict(shop, at("12:00"), shop.ali, [(shop.ali, at("12:00"), 30)])

    assert nearest == sorted(nearest)
    assert at("12:00") not in nearest
    assert all(moment.utcoffset() is not None for moment in nearest)


def test_just_taken_offers_fewer_before_when_the_day_has_just_begun(shop):
    nearest = nearest_after_conflict(shop, at("10:00"), shop.ali, [(shop.ali, at("10:00"), 30)])

    assert hhmm(nearest) == ["10:30", "10:45", "11:00"]


def test_just_taken_offers_only_slots_of_the_same_local_date(shop):
    nearest = nearest_after_conflict(shop, at("18:30"), shop.ali, [(shop.ali, at("18:30"), 30)])

    assert hhmm(nearest) == ["17:30", "17:45", "18:00"]
    assert {moment.astimezone(BERLIN).date() for moment in nearest} == {MON}


def test_just_taken_with_any_barber_suggests_slots_that_any_barber_still_has(shop):
    nearest = nearest_after_conflict(
        shop,
        at("10:00"),
        None,
        [(shop.ali, at("10:00"), 30), (shop.ben, at("10:00"), 45)],
    )

    # Before 10:00 only Ben's 09:00 and 09:15 fit; after, Ali is free again from 10:30.
    assert hhmm(nearest) == ["09:00", "09:15", "10:30", "10:45", "11:00"]


def test_just_taken_for_one_barber_only_suggests_that_barbers_slots(shop):
    nearest = nearest_after_conflict(shop, at("10:00"), shop.ali, [(shop.ali, at("10:00"), 30)])

    assert "09:00" not in hhmm(nearest)  # Ben's 09:00 is not an option for Ali


# --- Cancelled frees time (example 22) ----------------------------------------------------------


def test_a_cancelled_appointment_offers_its_time_online_again(shop):
    """Example 22."""
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    assert "10:00" not in hhmm(av.slots(shop.skin_fade, MON, barber=shop.ali, now=NOW))

    av.cancel(appointment, by_staff=True, now=NOW)

    assert status_of(appointment) == booking.Appointment.Status.CANCELLED
    assert "10:00" in hhmm(av.slots(shop.skin_fade, MON, barber=shop.ali, now=NOW))


def test_a_cancelled_time_can_be_confirmed_again_immediately(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    av.cancel(appointment, by_staff=False, now=NOW)

    again = av.book_online(shop.skin_fade, at("10:00"), barber=shop.ali, now=NOW)

    assert again.pk != appointment.pk


def test_cancelling_keeps_the_row_so_the_history_remains(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"), note="Allergic")
    av.cancel(appointment, by_staff=False, now=NOW)

    appointment.refresh_from_db()

    assert appointment.note == "Allergic"


# --- Rescheduling (example 23) ------------------------------------------------------------------


def test_a_client_can_move_an_appointment_by_15_minutes_into_its_own_old_time(shop):
    """Example 23: 10:00-10:30 moved to 10:15; its own old time is ignored."""
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"), note="Fade #2")

    av.reschedule(appointment, at("10:15"), by_staff=False, now=NOW)

    appointment.refresh_from_db()
    assert (appointment.starts_at, appointment.ends_at) == (at("10:15"), at("10:45"))


def test_rescheduling_keeps_the_same_appointment_and_its_note(shop):
    """Example 23: same row, same Appointment Note, no new Appointment."""
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"), note="Fade #2")

    av.reschedule(appointment, at("10:15"), by_staff=False, now=NOW)

    assert booking.Appointment.objects.count() == 1
    stored = booking.Appointment.objects.get(pk=appointment.pk)
    assert stored.note == "Fade #2"
    assert stored.status == booking.Appointment.Status.BOOKED


def test_online_rescheduling_ignores_the_appointments_own_buffer(shop):
    shop.configure(buffer_minutes=5)
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    av.reschedule(appointment, at("10:15"), by_staff=False, now=NOW)

    assert start_of(appointment) == at("10:15")


def test_online_rescheduling_frees_the_old_time_and_takes_the_new_one(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    av.reschedule(appointment, at("11:00"), by_staff=False, now=NOW)

    got = hhmm(av.slots(shop.skin_fade, MON, barber=shop.ali, now=NOW))
    assert "10:00" in got
    assert "11:00" not in got


def test_online_rescheduling_onto_another_appointment_is_just_taken_and_changes_nothing(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_appointment(shop.ali, shop.skin_fade, at("11:00"))

    with pytest.raises(av.SlotTaken):
        av.reschedule(appointment, at("11:15"), by_staff=False, now=NOW)

    assert start_of(appointment) == at("10:00")


def test_online_rescheduling_is_checked_like_a_new_appointment_so_the_break_is_refused(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    with pytest.raises(av.SlotTaken):
        av.reschedule(appointment, at("13:45"), by_staff=False, now=NOW)

    assert start_of(appointment) == at("10:00")


def test_online_rescheduling_inside_minimum_notice_is_refused(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("15:00", TUE))

    with pytest.raises(av.SlotTaken):
        av.reschedule(appointment, at("10:30"), by_staff=False, now=at("10:00"))

    assert start_of(appointment) == at("15:00", TUE)


def test_staff_can_move_an_appointment_into_its_own_old_time_without_warnings(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"), note="Fade #2")

    warnings = av.reschedule(appointment, at("10:15"), by_staff=True, now=NOW)

    assert warnings == set()
    assert start_of(appointment) == at("10:15")
    assert booking.Appointment.objects.get(pk=appointment.pk).note == "Fade #2"


def test_staff_rescheduling_returns_a_warning_for_each_rule_broken(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    warnings = av.reschedule(appointment, at("10:00", SAT), by_staff=True, now=NOW)

    assert rule_names(warnings) == {"OUTSIDE_ROTA"}
    assert start_of(appointment) == at("10:00", SAT)


def test_staff_cannot_reschedule_onto_another_appointment(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_appointment(shop.ali, shop.skin_fade, at("11:00"))

    with pytest.raises(av.DoubleBooking):
        av.reschedule(appointment, at("11:15"), by_staff=True, now=NOW)

    assert start_of(appointment) == at("10:00")


def test_staff_can_reschedule_to_start_exactly_when_another_appointment_ends(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_appointment(shop.ali, shop.skin_fade, at("11:00"))

    av.reschedule(appointment, at("11:30"), by_staff=True, now=NOW)

    assert start_of(appointment) == at("11:30")


# --- Cancellation Cutoff (example 24) -----------------------------------------------------------


@pytest.fixture
def tomorrow_ten(shop):
    """An Appointment on Tue 2027-03-09 at 10:00; the 24 hour Cutoff falls on Mon 10:00."""
    return make_appointment(shop.ali, shop.skin_fade, at("10:00", TUE))


def test_a_client_may_cancel_exactly_at_the_cutoff(shop, tomorrow_ten):
    """Example 24: Monday 10:00 is exactly 24 hours before."""
    av.cancel(tomorrow_ten, by_staff=False, now=at("10:00"))

    assert status_of(tomorrow_ten) == booking.Appointment.Status.CANCELLED


def test_a_client_may_not_cancel_one_minute_after_the_cutoff(shop, tomorrow_ten):
    """Example 24: Monday 10:01 is refused."""
    with pytest.raises(av.CutoffPassed):
        av.cancel(tomorrow_ten, by_staff=False, now=at("10:01"))

    assert status_of(tomorrow_ten) == booking.Appointment.Status.BOOKED


def test_staff_may_cancel_after_the_cutoff(shop, tomorrow_ten):
    """Example 24: staff cancel at 10:01 is allowed."""
    av.cancel(tomorrow_ten, by_staff=True, now=at("10:01"))

    assert status_of(tomorrow_ten) == booking.Appointment.Status.CANCELLED


def test_staff_may_cancel_after_the_appointment_has_started(shop, tomorrow_ten):
    av.cancel(tomorrow_ten, by_staff=True, now=at("10:30", TUE))

    assert status_of(tomorrow_ten) == booking.Appointment.Status.CANCELLED


def test_a_client_may_not_cancel_once_the_appointment_has_started(shop, tomorrow_ten):
    with pytest.raises(av.CutoffPassed):
        av.cancel(tomorrow_ten, by_staff=False, now=at("10:30", TUE))


def test_a_client_may_change_an_appointment_up_to_and_including_the_cutoff(shop, tomorrow_ten):
    assert av.client_may_change(tomorrow_ten, now=at("08:00")) is True
    assert av.client_may_change(tomorrow_ten, now=at("10:00")) is True


def test_a_client_may_not_change_an_appointment_after_the_cutoff(shop, tomorrow_ten):
    assert av.client_may_change(tomorrow_ten, now=at("10:01")) is False
    assert av.client_may_change(tomorrow_ten, now=at("09:00", TUE)) is False


def test_a_client_may_not_reschedule_after_the_cutoff(shop, tomorrow_ten):
    with pytest.raises(av.CutoffPassed):
        av.reschedule(tomorrow_ten, at("11:00", TUE), by_staff=False, now=at("10:01"))

    assert start_of(tomorrow_ten) == at("10:00", TUE)


def test_a_client_may_reschedule_exactly_at_the_cutoff(shop, tomorrow_ten):
    av.reschedule(tomorrow_ten, at("11:00", TUE), by_staff=False, now=at("10:00"))

    assert start_of(tomorrow_ten) == at("11:00", TUE)


def test_staff_may_reschedule_after_the_cutoff(shop, tomorrow_ten):
    av.reschedule(tomorrow_ten, at("11:00", TUE), by_staff=True, now=at("10:01"))

    assert start_of(tomorrow_ten) == at("11:00", TUE)


def test_the_cutoff_follows_the_shops_setting_in_hours(shop):
    shop.configure(cancellation_cutoff_hours=2)
    appointment = make_appointment(shop.ali, shop.skin_fade, at("12:00", TUE))

    assert av.client_may_change(appointment, now=at("10:00", TUE)) is True
    assert av.client_may_change(appointment, now=at("10:01", TUE)) is False


def test_a_cutoff_of_zero_hours_lets_the_client_change_until_the_start(shop):
    shop.configure(cancellation_cutoff_hours=0)
    appointment = make_appointment(shop.ali, shop.skin_fade, at("12:00", TUE))

    assert av.client_may_change(appointment, now=at("12:00", TUE)) is True
    assert av.client_may_change(appointment, now=at("12:01", TUE)) is False


# --- Example 25 and the Cutoff as real elapsed time across the clock change ---------------------


def test_the_cutoff_is_24_real_hours_even_when_the_clocks_change_in_between(shop):
    """Example 25 (cancellation half): Mon 2027-03-29 10:00 local is 08:00 UTC, so the Cutoff is
    Sun 2027-03-28 10:00 local, which is 08:00 UTC too."""
    appointment = make_appointment(
        shop.ali, shop.skin_fade, at("10:00", datetime.date(2027, 3, 29))
    )

    assert av.client_may_change(appointment, now=local("2027-03-28", "10:00")) is True
    assert av.client_may_change(appointment, now=local("2027-03-28", "10:01")) is False


def test_a_cutoff_spanning_the_spring_forward_night_is_real_hours_not_wall_clock_hours(shop):
    """Sun 2027-03-28 10:00 local is 08:00 UTC. 24 real hours earlier is Sat 08:00 UTC, which is
    09:00 local (the clocks were still on winter time). Counting 24 wall-clock hours would give
    Sat 10:00 local."""
    appointment = make_appointment(
        shop.ali, shop.skin_fade, at("10:00", datetime.date(2027, 3, 28))
    )

    assert av.client_may_change(appointment, now=local("2027-03-27", "09:00")) is True
    assert av.client_may_change(appointment, now=local("2027-03-27", "09:30")) is False


def test_an_appointment_after_spring_forward_is_stored_as_08_00_utc(shop):
    """Example 25: Mon 2027-03-29 10:00 local; Mon 2027-03-22 10:00 local is 09:00 UTC."""
    now = local("2027-03-22", "08:00")
    after = av.book_online(
        shop.skin_fade, at("10:00", datetime.date(2027, 3, 29)), barber=shop.ali, now=now
    )
    before = av.book_online(
        shop.skin_fade, at("10:00", datetime.date(2027, 3, 22)), barber=shop.ali, now=NOW
    )

    after.refresh_from_db()
    before.refresh_from_db()
    assert after.starts_at.astimezone(UTC) == datetime.datetime(2027, 3, 29, 8, 0, tzinfo=UTC)
    assert before.starts_at.astimezone(UTC) == datetime.datetime(2027, 3, 22, 9, 0, tzinfo=UTC)


# --- Only a Booked Appointment can be cancelled or rescheduled (decision of 3 Dec 2026) ---------

FINAL_STATUSES = ["COMPLETED", "NO_SHOW", "CANCELLED"]
BY_STAFF = [False, True]
BY_STAFF_IDS = ["by_client", "by_staff"]


@pytest.mark.parametrize("by_staff", BY_STAFF, ids=BY_STAFF_IDS)
@pytest.mark.parametrize("status", FINAL_STATUSES)
def test_an_appointment_that_is_completed_no_show_or_cancelled_cannot_be_cancelled(
    shop, status, by_staff
):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"), status=status)

    with pytest.raises(av.NotBooked):
        av.cancel(appointment, by_staff=by_staff, now=NOW)

    assert status_of(appointment) == booking.Appointment.Status[status]
    assert start_of(appointment) == at("10:00")


@pytest.mark.parametrize("by_staff", BY_STAFF, ids=BY_STAFF_IDS)
@pytest.mark.parametrize("status", FINAL_STATUSES)
def test_an_appointment_that_is_completed_no_show_or_cancelled_cannot_be_rescheduled(
    shop, status, by_staff
):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"), status=status)

    with pytest.raises(av.NotBooked):
        av.reschedule(appointment, at("12:00"), by_staff=by_staff, now=NOW)

    assert status_of(appointment) == booking.Appointment.Status[status]
    assert (start_of(appointment), appointment.ends_at) == (at("10:00"), at("10:30"))


def test_a_booked_appointment_can_still_be_cancelled_and_rescheduled(shop):
    to_cancel = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    to_move = make_appointment(shop.ali, shop.skin_fade, at("11:00"))

    av.cancel(to_cancel, by_staff=False, now=NOW)
    av.reschedule(to_move, at("12:00"), by_staff=False, now=NOW)

    assert status_of(to_cancel) == booking.Appointment.Status.CANCELLED
    assert start_of(to_move) == at("12:00")


def test_cancelling_the_same_appointment_twice_refuses_the_second_time(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    av.cancel(appointment, by_staff=True, now=NOW)

    with pytest.raises(av.NotBooked):
        av.cancel(appointment, by_staff=True, now=NOW)


def test_a_stale_copy_of_a_cancelled_appointment_can_neither_be_cancelled_nor_moved(shop):
    """Two screens hold the same Appointment; one cancels it. The other's copy still says Booked."""
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    stale = booking.Appointment.objects.get(pk=appointment.pk)
    av.cancel(appointment, by_staff=True, now=NOW)

    with pytest.raises(av.NotBooked):
        av.cancel(stale, by_staff=True, now=NOW)
    with pytest.raises(av.NotBooked):
        av.reschedule(stale, at("11:00"), by_staff=True, now=NOW)

    stored = booking.Appointment.objects.get(pk=appointment.pk)
    assert stored.status == booking.Appointment.Status.CANCELLED
    assert stored.starts_at == at("10:00")


# --- Buffer when rescheduling ---------------------------------------------------------------------


def test_online_rescheduling_into_the_buffer_of_another_appointment_is_just_taken(shop):
    """Buffer 5: Ali has 10:00-10:30, so 10:30 is no Slot. Moving the 11:00 there is refused."""
    shop.configure(buffer_minutes=5)
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    moving = make_appointment(shop.ali, shop.skin_fade, at("11:00"))

    with pytest.raises(av.SlotTaken):
        av.reschedule(moving, at("10:30"), by_staff=False, now=NOW)

    assert start_of(moving) == at("11:00")


def test_online_rescheduling_to_the_first_time_after_the_buffer_works(shop):
    shop.configure(buffer_minutes=5)
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    moving = make_appointment(shop.ali, shop.skin_fade, at("11:00"))

    av.reschedule(moving, at("10:45"), by_staff=False, now=NOW)

    assert start_of(moving) == at("10:45")
