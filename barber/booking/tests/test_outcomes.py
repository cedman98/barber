"""Appointment outcomes on the Counter Screen (docs/specs/counter.md, section 4).

A Booked Appointment that has started can be marked Completed or No-show. An outcome can be
corrected on the same local day (in the Shop's time zone) and not later. ``needs_outcome`` lists the
Booked Appointments that have ended without one, oldest first.

Day: Monday 2027-03-08. Ali's Skin fade at 10:00 takes 30 minutes. The Shop is on Europe/Berlin
(UTC+1 in winter, UTC+2 from Sunday 2027-03-28).
"""

import datetime

import pytest

from barber.booking.tests.factories import make_appointment
from barber.booking.tests.helpers import MON, TUE, WED, at, av, booking, local
from barber.tenancy.context import shop_context

SECOND = datetime.timedelta(seconds=1)


def status(name):
    return booking.Appointment.Status[name]


def reloaded(appointment):
    appointment.refresh_from_db()
    return appointment


def booked_at_ten(shop, **kwargs):
    return make_appointment(shop.ali, shop.skin_fade, at("10:00"), **kwargs)


def with_outcome(shop, outcome, recorded_at, start=None):
    """A Skin fade of Ali that got its outcome at ``recorded_at`` (through the real function)."""
    appointment = make_appointment(shop.ali, shop.skin_fade, start or at("10:00"))
    av.record_outcome(appointment, status(outcome), now=recorded_at)
    return reloaded(appointment)


# --- Recording an outcome -------------------------------------------------------------------------


def test_an_appointment_that_has_started_can_be_marked_completed(shop):
    appointment = booked_at_ten(shop)

    av.record_outcome(appointment, status("COMPLETED"), now=at("10:20"))

    assert reloaded(appointment).status == status("COMPLETED")


def test_an_appointment_that_has_started_can_be_marked_no_show(shop):
    appointment = booked_at_ten(shop)

    av.record_outcome(appointment, status("NO_SHOW"), now=at("10:20"))

    assert reloaded(appointment).status == status("NO_SHOW")


def test_an_appointment_can_be_marked_exactly_when_it_starts(shop):
    appointment = booked_at_ten(shop)

    av.record_outcome(appointment, status("NO_SHOW"), now=at("10:00"))

    assert reloaded(appointment).status == status("NO_SHOW")


def test_an_appointment_cannot_be_marked_one_second_before_it_starts(shop):
    appointment = booked_at_ten(shop)

    with pytest.raises(av.NotStarted):
        av.record_outcome(appointment, status("COMPLETED"), now=at("10:00") - SECOND)

    assert reloaded(appointment).status == status("BOOKED")


def test_an_appointment_that_has_not_started_cannot_be_marked_no_show(shop):
    appointment = booked_at_ten(shop)

    with pytest.raises(av.NotStarted):
        av.record_outcome(appointment, status("NO_SHOW"), now=at("09:00"))

    assert reloaded(appointment).status == status("BOOKED")


def test_an_appointment_can_be_marked_long_after_it_ended_and_on_a_later_day(shop):
    appointment = booked_at_ten(shop)

    av.record_outcome(appointment, status("COMPLETED"), now=at("09:00", WED))

    assert reloaded(appointment).status == status("COMPLETED")


def test_an_appointment_can_be_marked_while_it_is_still_running(shop):
    appointment = booked_at_ten(shop)

    av.record_outcome(appointment, status("COMPLETED"), now=at("10:29"))

    assert reloaded(appointment).status == status("COMPLETED")


def test_recording_an_outcome_remembers_when_it_was_recorded(shop):
    appointment = booked_at_ten(shop)

    av.record_outcome(appointment, status("COMPLETED"), now=at("11:45"))

    assert reloaded(appointment).outcome_at == at("11:45")


def test_the_object_the_caller_holds_shows_the_outcome_too(shop):
    appointment = booked_at_ten(shop)

    av.record_outcome(appointment, status("NO_SHOW"), now=at("10:20"))

    assert appointment.status == status("NO_SHOW")


def test_a_cancelled_appointment_cannot_get_an_outcome(shop):
    appointment = booked_at_ten(shop, status="CANCELLED")

    with pytest.raises((av.NotStarted, av.NotBooked)):
        av.record_outcome(appointment, status("COMPLETED"), now=at("11:00"))

    assert reloaded(appointment).status == status("CANCELLED")


def test_an_appointment_that_already_has_an_outcome_is_not_marked_again_by_record_outcome(shop):
    appointment = with_outcome(shop, "COMPLETED", at("10:40"))

    with pytest.raises((av.NotStarted, av.NotBooked)):
        av.record_outcome(appointment, status("NO_SHOW"), now=at("10:50"))

    assert reloaded(appointment).status == status("COMPLETED")


def test_marking_an_outcome_with_a_naive_now_is_refused_and_changes_nothing(shop):
    appointment = booked_at_ten(shop)

    with pytest.raises(ValueError):
        av.record_outcome(appointment, status("COMPLETED"), now=datetime.datetime(2027, 3, 8, 11))

    assert reloaded(appointment).status == status("BOOKED")


def test_an_appointment_of_another_shop_cannot_be_marked(shop, other_shop):
    foreign = make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00"))

    with pytest.raises(av.WrongShop):
        av.record_outcome(foreign, status("COMPLETED"), now=at("11:00"))


# --- Correcting an outcome ------------------------------------------------------------------------


def test_completed_can_be_corrected_to_no_show_on_the_same_day(shop):
    appointment = with_outcome(shop, "COMPLETED", at("10:40"))

    av.correct_outcome(appointment, status("NO_SHOW"), now=at("16:00"))

    assert reloaded(appointment).status == status("NO_SHOW")


def test_no_show_can_be_corrected_to_completed_on_the_same_day(shop):
    appointment = with_outcome(shop, "NO_SHOW", at("10:40"))

    av.correct_outcome(appointment, status("COMPLETED"), now=at("16:00"))

    assert reloaded(appointment).status == status("COMPLETED")


def test_an_outcome_can_be_taken_back_to_booked_on_the_same_day(shop):
    appointment = with_outcome(shop, "COMPLETED", at("10:40"))

    av.correct_outcome(appointment, status("BOOKED"), now=at("16:00"))

    assert reloaded(appointment).status == status("BOOKED")


def test_an_appointment_taken_back_to_booked_needs_an_outcome_again(shop):
    appointment = with_outcome(shop, "COMPLETED", at("10:40"))
    av.correct_outcome(appointment, status("BOOKED"), now=at("16:00"))

    assert av.needs_outcome(now=at("17:00")) == [appointment]


def test_an_outcome_can_be_corrected_in_the_last_second_of_the_local_day(shop):
    appointment = with_outcome(shop, "COMPLETED", at("10:40"))
    last_second = local(TUE, "00:00") - SECOND

    av.correct_outcome(appointment, status("NO_SHOW"), now=last_second)

    assert reloaded(appointment).status == status("NO_SHOW")


def test_an_outcome_cannot_be_corrected_from_midnight_of_the_next_local_day(shop):
    appointment = with_outcome(shop, "COMPLETED", at("10:40"))

    with pytest.raises(av.CannotCorrect):
        av.correct_outcome(appointment, status("NO_SHOW"), now=local(TUE, "00:00"))

    assert reloaded(appointment).status == status("COMPLETED")


def test_an_outcome_cannot_be_corrected_the_next_day_even_within_24_hours(shop):
    appointment = with_outcome(shop, "COMPLETED", local(MON, "23:30"))

    with pytest.raises(av.CannotCorrect):
        av.correct_outcome(appointment, status("NO_SHOW"), now=local(TUE, "00:30"))

    assert reloaded(appointment).status == status("COMPLETED")


def test_the_local_day_decides_not_the_utc_day_when_it_is_already_the_next_day_in_utc(shop):
    # 23:30 Berlin on Monday is 22:30 UTC; 00:30 Berlin on Tuesday is 23:30 UTC, still Monday there.
    appointment = with_outcome(shop, "NO_SHOW", local(MON, "23:30"))

    with pytest.raises(av.CannotCorrect):
        av.correct_outcome(appointment, status("COMPLETED"), now=local(TUE, "00:30"))


def test_the_local_day_decides_not_the_utc_day_when_it_is_still_the_previous_day_in_utc(shop):
    # 00:30 Berlin on Tuesday is 23:30 UTC on Monday; 01:30 Berlin is 00:30 UTC on Tuesday.
    appointment = with_outcome(shop, "NO_SHOW", local(TUE, "00:30"))

    av.correct_outcome(appointment, status("COMPLETED"), now=local(TUE, "01:30"))

    assert reloaded(appointment).status == status("COMPLETED")


def test_the_day_counts_from_when_the_outcome_was_recorded_not_from_the_appointment(shop):
    appointment = with_outcome(shop, "COMPLETED", at("09:00", TUE))  # recorded a day late

    av.correct_outcome(appointment, status("NO_SHOW"), now=at("18:00", TUE))

    assert reloaded(appointment).status == status("NO_SHOW")


def test_an_outcome_recorded_late_cannot_be_corrected_on_the_day_after_that(shop):
    appointment = with_outcome(shop, "COMPLETED", at("09:00", TUE))

    with pytest.raises(av.CannotCorrect):
        av.correct_outcome(appointment, status("NO_SHOW"), now=at("09:00", WED))


def test_a_day_with_a_daylight_saving_switch_is_one_local_day(shop):
    sunday = datetime.date(2027, 3, 28)  # clocks go forward: the day is 23 hours long
    appointment = make_appointment(shop.ali, shop.skin_fade, local(sunday, "00:30"))
    av.record_outcome(appointment, status("COMPLETED"), now=local(sunday, "00:45"))

    av.correct_outcome(appointment, status("NO_SHOW"), now=local(sunday, "23:59"))

    assert reloaded(appointment).status == status("NO_SHOW")


def test_the_day_after_a_daylight_saving_switch_is_a_new_day(shop):
    sunday = datetime.date(2027, 3, 28)
    appointment = make_appointment(shop.ali, shop.skin_fade, local(sunday, "00:30"))
    av.record_outcome(appointment, status("COMPLETED"), now=local(sunday, "00:45"))

    with pytest.raises(av.CannotCorrect):
        av.correct_outcome(
            appointment, status("NO_SHOW"), now=local(sunday + datetime.timedelta(1))
        )


def test_an_appointment_without_an_outcome_cannot_be_corrected(shop):
    appointment = booked_at_ten(shop)

    with pytest.raises(av.CannotCorrect):
        av.correct_outcome(appointment, status("COMPLETED"), now=at("11:00"))

    assert reloaded(appointment).status == status("BOOKED")


def test_a_cancelled_appointment_cannot_be_corrected(shop):
    appointment = booked_at_ten(shop, status="CANCELLED")

    with pytest.raises(av.CannotCorrect):
        av.correct_outcome(appointment, status("COMPLETED"), now=at("11:00"))

    assert reloaded(appointment).status == status("CANCELLED")


def test_correcting_an_outcome_with_a_naive_now_is_refused(shop):
    appointment = with_outcome(shop, "COMPLETED", at("10:40"))

    with pytest.raises(ValueError):
        av.correct_outcome(appointment, status("NO_SHOW"), now=datetime.datetime(2027, 3, 8, 12))

    assert reloaded(appointment).status == status("COMPLETED")


def test_an_outcome_of_another_shop_cannot_be_corrected(shop, other_shop):
    foreign = make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00"))
    with shop_context(other_shop.shop):
        av.record_outcome(foreign, status("COMPLETED"), now=at("10:40"))

    with pytest.raises(av.WrongShop):
        av.correct_outcome(foreign, status("NO_SHOW"), now=at("11:00"))


# --- Appointments that need an outcome ------------------------------------------------------------


def test_an_appointment_that_ended_without_an_outcome_needs_one(shop):
    appointment = booked_at_ten(shop)

    assert av.needs_outcome(now=at("10:31")) == [appointment]


def test_an_appointment_that_is_still_running_does_not_need_an_outcome_yet(shop):
    booked_at_ten(shop)

    assert av.needs_outcome(now=at("10:29")) == []


def test_an_appointment_that_has_not_started_does_not_need_an_outcome(shop):
    booked_at_ten(shop)

    assert av.needs_outcome(now=at("09:00")) == []


def test_an_appointment_that_ended_one_second_ago_needs_an_outcome(shop):
    appointment = booked_at_ten(shop)

    assert av.needs_outcome(now=at("10:30") + SECOND) == [appointment]


def test_appointments_needing_an_outcome_come_oldest_first_across_days(shop):
    newest = make_appointment(shop.ben, shop.skin_fade, at("09:00", WED))
    oldest = make_appointment(shop.ali, shop.skin_fade, at("15:00", MON))
    middle = make_appointment(shop.ben, shop.skin_fade, at("11:00", TUE))
    middle_same_day_later = make_appointment(shop.ali, shop.skin_fade, at("16:00", TUE))

    assert av.needs_outcome(now=at("20:00", WED)) == [
        oldest,
        middle,
        middle_same_day_later,
        newest,
    ]


def test_appointments_that_got_an_outcome_do_not_need_one(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"), status="COMPLETED")
    make_appointment(shop.ali, shop.skin_fade, at("11:00"), status="NO_SHOW")

    assert av.needs_outcome(now=at("20:00")) == []


def test_cancelled_appointments_do_not_need_an_outcome(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"), status="CANCELLED")

    assert av.needs_outcome(now=at("20:00")) == []


def test_an_appointment_leaves_the_list_once_it_gets_an_outcome(shop):
    appointment = booked_at_ten(shop)
    av.record_outcome(appointment, status("NO_SHOW"), now=at("11:00"))

    assert av.needs_outcome(now=at("11:01")) == []


def test_the_list_of_appointments_needing_an_outcome_shows_only_this_shops_appointments(
    shop, other_shop
):
    make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00"))
    mine = booked_at_ten(shop)

    assert av.needs_outcome(now=at("20:00")) == [mine]


def test_asking_for_appointments_needing_an_outcome_with_a_naive_now_is_refused(shop):
    with pytest.raises(ValueError):
        av.needs_outcome(now=datetime.datetime(2027, 3, 8, 20))
