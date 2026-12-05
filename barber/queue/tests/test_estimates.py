"""Spec section 4: the counter screen's estimated start for each Waiting Walk-in.

Estimates are exact minutes (no Start-time Grid, no Buffer), follow each Barber's own Queue order,
wait for the Walk-in In the Chair, keep clear of Booked Appointments, Closures and Absences, and
only use gaps inside one Rota interval. Day: Monday 2027-03-08. Ali's Rota is 10:00-14:00 and
15:00-19:00; Ben's is 09:00-17:00. Ali's Skin fade takes 30 minutes, Ben's 45, Colour 90 for both.
"""

import datetime

import pytest

from barber.booking.tests.factories import make_absence, make_appointment, make_closure
from barber.queue.tests.support import at, estimates, local, make_walk_in, order, wi


def estimate_for(shop, barber, service, now, **kwargs):
    """The estimate of one Walk-in added to an empty Queue at ``now``."""
    walk_in = make_walk_in(barber, service, name="Subject", added_at=now, **kwargs)
    return estimates(wi.waiting(now=now))[walk_in.name]


# --- A free Barber: the walk-in is served now, or when the Rota starts -------------------------


def test_a_walk_in_for_a_free_barber_is_estimated_at_the_current_minute(shop):
    assert estimate_for(shop, shop.ali, shop.skin_fade, at("11:00")) == at("11:00")


def test_estimates_are_exact_minutes_not_on_the_start_time_grid(shop):
    assert estimate_for(shop, shop.ali, shop.skin_fade, at("11:07")) == at("11:07")


def test_the_estimate_is_an_aware_datetime(shop):
    estimate = estimate_for(shop, shop.ali, shop.skin_fade, at("11:07"))

    assert estimate.utcoffset() is not None


def test_a_walk_in_before_the_rota_starts_is_estimated_at_the_start_of_the_next_rota_interval(shop):
    assert estimate_for(shop, shop.ali, shop.skin_fade, at("08:00")) == at("10:00")


def test_each_barbers_walk_ins_are_estimated_against_that_barbers_own_rota(shop):
    make_walk_in(shop.ali, shop.skin_fade, name="Ali's", added_at=at("08:00"))
    make_walk_in(shop.ben, shop.skin_fade, name="Ben's", added_at=at("08:01"))

    assert estimates(wi.waiting(now=at("08:02"))) == {"Ali's": at("10:00"), "Ben's": at("09:00")}


def test_the_buffer_does_not_apply_to_walk_ins(shop):
    shop.configure(buffer_minutes=15)
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))  # ends 10:30

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("10:05")) == at("10:30")


def test_the_buffer_is_not_added_between_two_walk_ins(shop):
    shop.configure(buffer_minutes=15)
    make_walk_in(shop.ali, shop.skin_fade, name="First", added_at=at("11:00"))
    make_walk_in(shop.ali, shop.skin_fade, name="Second", added_at=at("11:01"))

    assert estimates(wi.waiting(now=at("11:02"))) == {"First": at("11:02"), "Second": at("11:32")}


# --- Several Walk-ins for one Barber, in Queue order -------------------------------------------


def test_each_walk_in_waits_for_the_ones_ahead_of_it_for_the_same_barber(shop):
    make_walk_in(shop.ali, shop.skin_fade, name="First", added_at=at("11:00"))
    make_walk_in(shop.ali, shop.colour, name="Second", added_at=at("11:01"))
    make_walk_in(shop.ali, shop.skin_fade, name="Third", added_at=at("11:02"))

    assert estimates(wi.waiting(now=at("11:05"))) == {
        "First": at("11:05"),
        "Second": at("11:35"),
        "Third": at("13:05"),
    }


def test_walk_ins_for_another_barber_do_not_delay_this_barbers_estimates(shop):
    make_walk_in(shop.ben, shop.colour, name="Ben's long one", added_at=at("11:00"))
    make_walk_in(shop.ali, shop.skin_fade, name="Ali's", added_at=at("11:01"))

    assert estimates(wi.waiting(now=at("11:05")))["Ali's"] == at("11:05")


def test_a_walk_ins_own_duration_with_the_barbers_override_is_used(shop):
    make_walk_in(shop.ben, shop.skin_fade, name="First", added_at=at("11:00"), duration=45)
    make_walk_in(shop.ben, shop.skin_fade, name="Second", added_at=at("11:01"), duration=45)

    assert estimates(wi.waiting(now=at("11:05")))["Second"] == at("11:50")


def test_moving_a_walk_in_up_changes_the_estimates_to_match_the_new_order(shop):
    make_walk_in(shop.ali, shop.skin_fade, name="First", added_at=at("11:00"))
    second = make_walk_in(shop.ali, shop.colour, name="Second", added_at=at("11:01"))

    wi.move_up(second, now=at("11:05"))

    entries = wi.waiting(now=at("11:05"))
    assert order(entries) == ["Second", "First"]
    assert estimates(entries) == {"Second": at("11:05"), "First": at("12:35")}


def test_changing_the_barber_moves_the_walk_in_to_the_new_barbers_estimates(shop):
    make_walk_in(shop.ali, shop.colour, name="Ali's long one", added_at=at("11:00"))
    other = make_walk_in(shop.ali, shop.skin_fade, name="Other", added_at=at("11:01"))
    assert estimates(wi.waiting(now=at("11:05")))["Other"] == at("12:35")

    wi.change_barber(other, shop.ben, now=at("11:05"))

    assert estimates(wi.waiting(now=at("11:05")))["Other"] == at("11:05")


def test_walk_ins_who_left_or_were_completed_no_longer_delay_the_estimates(shop):
    make_walk_in(shop.ali, shop.colour, name="Gone", state="LEFT", added_at=at("10:00"))
    make_walk_in(shop.ali, shop.colour, name="Done", state="COMPLETED", added_at=at("10:01"))
    make_walk_in(shop.ali, shop.skin_fade, name="Waiting", added_at=at("10:02"))

    assert estimates(wi.waiting(now=at("11:00"))) == {"Waiting": at("11:00")}


# --- The Walk-in In the Chair -------------------------------------------------------------------


def test_the_barber_is_free_when_the_walk_in_in_the_chair_is_expected_to_finish(shop):
    make_walk_in(
        shop.ali, shop.skin_fade, name="Served", state="IN_THE_CHAIR", started_at=at("11:00")
    )
    make_walk_in(shop.ali, shop.skin_fade, name="Next", added_at=at("11:01"))

    assert estimates(wi.waiting(now=at("11:10"))) == {"Next": at("11:30")}


def test_the_estimate_is_the_current_minute_when_the_chair_walk_in_finishes_exactly_now(shop):
    make_walk_in(
        shop.ali, shop.skin_fade, name="Served", state="IN_THE_CHAIR", started_at=at("11:00")
    )
    make_walk_in(shop.ali, shop.skin_fade, name="Next", added_at=at("11:01"))

    assert estimates(wi.waiting(now=at("11:30"))) == {"Next": at("11:30")}


def test_a_walk_in_in_the_chair_who_has_overrun_is_expected_to_finish_now(shop):
    make_walk_in(
        shop.ali, shop.skin_fade, name="Served", state="IN_THE_CHAIR", started_at=at("11:00")
    )
    make_walk_in(shop.ali, shop.skin_fade, name="Next", added_at=at("11:01"))

    assert estimates(wi.waiting(now=at("11:45"))) == {"Next": at("11:45")}


def test_an_overrunning_walk_in_in_the_chair_pushes_the_queue_back_a_minute_at_a_time(shop):
    make_walk_in(
        shop.ali, shop.skin_fade, name="Served", state="IN_THE_CHAIR", started_at=at("11:00")
    )
    make_walk_in(shop.ali, shop.skin_fade, name="Next", added_at=at("11:01"))
    make_walk_in(shop.ali, shop.skin_fade, name="After", added_at=at("11:02"))

    assert estimates(wi.waiting(now=at("11:46"))) == {"Next": at("11:46"), "After": at("12:16")}


def test_a_walk_in_in_the_chair_for_another_barber_does_not_delay_this_barber(shop):
    make_walk_in(shop.ben, shop.colour, name="Served", state="IN_THE_CHAIR", started_at=at("11:00"))
    make_walk_in(shop.ali, shop.skin_fade, name="Ali's", added_at=at("11:01"))

    assert estimates(wi.waiting(now=at("11:10"))) == {"Ali's": at("11:10")}


def test_the_barbers_own_duration_for_the_chair_walk_in_is_used(shop):
    make_walk_in(
        shop.ben,
        shop.skin_fade,
        name="Served",
        state="IN_THE_CHAIR",
        started_at=at("11:00"),
        duration=45,
    )
    make_walk_in(shop.ben, shop.skin_fade, name="Next", added_at=at("11:01"))

    assert estimates(wi.waiting(now=at("11:10"))) == {"Next": at("11:45")}


def test_a_walk_in_in_the_chair_who_was_squeezed_in_still_waits_for_the_appointment(shop):
    """Started 10:15 for 30 minutes into a 10:30 Appointment: the Appointment keeps its time and
    the Barber is free only once it is over."""
    make_appointment(shop.ali, shop.skin_fade, at("10:30"))
    make_walk_in(
        shop.ali,
        shop.skin_fade,
        name="Squeezed",
        state="IN_THE_CHAIR",
        started_at=at("10:15"),
        squeeze_in=True,
    )
    make_walk_in(shop.ali, shop.skin_fade, name="Next", added_at=at("10:16"))

    assert estimates(wi.waiting(now=at("10:20"))) == {"Next": at("11:00")}


# --- Booked Appointments keep their times -------------------------------------------------------


def test_a_walk_in_fits_a_gap_that_is_exactly_long_enough(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:30"))

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("10:00")) == at("10:00")


def test_a_walk_in_does_not_fit_a_gap_one_minute_too_short_and_goes_after_the_appointment(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:29"))  # ends 10:59

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("10:00")) == at("10:59")


def test_a_walk_in_is_estimated_right_when_an_appointment_ends(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))  # ends 10:30

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("10:10")) == at("10:30")


def test_a_long_service_skips_a_gap_that_is_too_short_for_it_and_uses_the_next_one(shop):
    make_appointment(shop.ali, shop.skin_fade, at("11:29"))  # ends 11:59; gap from 10:00 is 89 min

    assert estimate_for(shop, shop.ali, shop.colour, at("10:00")) == at("11:59")


def test_a_long_service_fits_a_gap_that_is_exactly_its_length(shop):
    make_appointment(shop.ali, shop.skin_fade, at("11:30"))

    assert estimate_for(shop, shop.ali, shop.colour, at("10:00")) == at("10:00")


def test_a_walk_in_skips_a_small_gap_between_two_appointments(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))  # ends 10:30
    make_appointment(shop.ali, shop.skin_fade, at("10:45"))  # 15-minute gap, ends 11:15

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("10:00")) == at("11:15")


def test_a_walk_in_uses_a_gap_between_two_appointments_that_is_exactly_long_enough(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))  # ends 10:30
    make_appointment(shop.ali, shop.skin_fade, at("11:00"))

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("10:00")) == at("10:30")


def test_the_second_walk_in_goes_after_the_appointment_when_the_first_fills_the_gap(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:30"))
    make_walk_in(shop.ali, shop.skin_fade, name="First", added_at=at("09:50"))
    make_walk_in(shop.ali, shop.skin_fade, name="Second", added_at=at("09:51"))

    assert estimates(wi.waiting(now=at("10:00"))) == {"First": at("10:00"), "Second": at("11:00")}


@pytest.mark.parametrize("status", ["CANCELLED", "COMPLETED", "NO_SHOW"])
def test_appointments_that_are_not_booked_do_not_block_a_walk_in(shop, status):
    make_appointment(shop.ali, shop.skin_fade, at("10:15"), status=status)

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("10:00")) == at("10:00")


def test_another_barbers_appointments_do_not_block_a_walk_in(shop):
    make_appointment(shop.ben, shop.skin_fade, at("10:15"))

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("10:00")) == at("10:00")


def test_an_appointment_on_another_day_does_not_block_a_walk_in(shop):
    make_appointment(shop.ali, shop.skin_fade, local("2027-03-09", "10:15"))

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("10:00")) == at("10:00")


# --- Rota: intervals, breaks, and "not today" ---------------------------------------------------


def test_a_walk_in_that_just_fits_before_the_end_of_a_rota_interval_starts_now(shop):
    assert estimate_for(shop, shop.ali, shop.skin_fade, at("13:30")) == at("13:30")


def test_a_walk_in_one_minute_too_long_for_the_rest_of_the_interval_waits_for_the_next(shop):
    assert estimate_for(shop, shop.ali, shop.skin_fade, at("13:31")) == at("15:00")


def test_a_walk_in_during_the_break_is_estimated_at_the_start_of_the_next_interval(shop):
    assert estimate_for(shop, shop.ali, shop.skin_fade, at("14:20")) == at("15:00")


def test_a_walk_in_is_never_split_across_a_break(shop):
    # Colour takes 90 minutes: 13:00-14:30 would cross the 14:00-15:00 break.
    assert estimate_for(shop, shop.ali, shop.colour, at("13:00")) == at("15:00")


def test_the_last_walk_in_that_fits_before_the_rota_ends_starts_now(shop):
    assert estimate_for(shop, shop.ali, shop.skin_fade, at("18:30")) == at("18:30")


def test_a_walk_in_one_minute_too_long_for_the_last_interval_is_not_today(shop):
    assert estimate_for(shop, shop.ali, shop.skin_fade, at("18:31")) is None


def test_a_walk_in_after_the_rota_has_ended_is_not_today(shop):
    assert estimate_for(shop, shop.ali, shop.skin_fade, at("19:30")) is None


def test_a_walk_in_for_a_barber_with_no_rota_that_day_is_not_today(shop):
    saturday = local("2027-03-13", "11:00")  # Ali does not work Saturdays

    assert estimate_for(shop, shop.ali, shop.skin_fade, saturday) is None


def test_the_same_day_a_barber_with_a_rota_is_estimated_normally(shop):
    saturday = local("2027-03-13", "11:00")  # Ben works Saturdays

    assert estimate_for(shop, shop.ben, shop.skin_fade, saturday) == saturday


def test_a_walk_in_for_a_barber_who_has_already_left_the_shop_is_not_today(shop):
    shop.set_leaving_date(shop.ali, datetime.date(2027, 3, 8))

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("11:00")) is None


def test_queued_walk_ins_that_no_longer_fit_today_are_not_today(shop):
    make_walk_in(shop.ali, shop.skin_fade, name="Fits", added_at=at("18:00"))
    make_walk_in(shop.ali, shop.skin_fade, name="Too late", added_at=at("18:01"))

    assert estimates(wi.waiting(now=at("18:15"))) == {"Fits": at("18:15"), "Too late": None}


def test_a_walk_in_who_is_not_today_still_appears_in_the_queue_in_order(shop):
    make_walk_in(shop.ali, shop.skin_fade, name="Late", added_at=at("18:00"))
    make_walk_in(shop.ben, shop.skin_fade, name="Ben's", added_at=at("18:01"))

    entries = wi.waiting(now=at("18:45"))

    assert order(entries) == ["Late", "Ben's"]
    assert estimates(entries) == {"Late": None, "Ben's": None}


# --- Closures and Absences ----------------------------------------------------------------------


def test_a_walk_in_during_a_closure_is_estimated_when_the_closure_ends(shop):
    make_closure(shop.shop, at("11:00"), at("12:00"))

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("11:10")) == at("12:00")


def test_a_walk_in_that_just_fits_before_a_closure_starts_now(shop):
    make_closure(shop.shop, at("12:00"), at("13:00"))

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("11:30")) == at("11:30")


def test_a_walk_in_one_minute_too_long_for_the_time_before_a_closure_goes_after_it(shop):
    make_closure(shop.shop, at("12:00"), at("13:00"))

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("11:31")) == at("13:00")


def test_a_closure_stops_every_barbers_estimates(shop):
    make_closure(shop.shop, at("11:00"), at("12:00"))
    make_walk_in(shop.ali, shop.skin_fade, name="Ali's", added_at=at("11:01"))
    make_walk_in(shop.ben, shop.skin_fade, name="Ben's", added_at=at("11:02"))

    assert estimates(wi.waiting(now=at("11:10"))) == {"Ali's": at("12:00"), "Ben's": at("12:00")}


def test_a_closure_that_swallows_the_rest_of_the_interval_moves_the_walk_in_to_the_next(shop):
    make_closure(shop.shop, at("12:00"), at("14:00"))

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("11:31")) == at("15:00")


def test_a_closure_for_the_rest_of_the_day_makes_the_estimate_not_today(shop):
    make_closure(shop.shop, at("11:00"), local("2027-03-09", "00:00"))

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("11:10")) is None


def test_an_absence_moves_that_barbers_walk_ins_to_when_it_ends(shop):
    make_absence(shop.ali, at("10:00"), at("12:00"))

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("10:30")) == at("12:00")


def test_an_absence_does_not_affect_another_barbers_walk_ins(shop):
    make_absence(shop.ali, at("10:00"), at("12:00"))

    assert estimate_for(shop, shop.ben, shop.skin_fade, at("10:30")) == at("10:30")


def test_an_absence_for_the_rest_of_the_day_makes_the_estimate_not_today(shop):
    make_absence(shop.ali, at("10:00"), local("2027-03-09", "00:00"))

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("10:30")) is None


def test_a_walk_in_finishing_exactly_when_an_absence_starts_is_not_blocked(shop):
    make_absence(shop.ali, at("11:00"), at("12:00"))

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("10:30")) == at("10:30")


def test_a_walk_in_goes_after_both_an_absence_and_an_appointment_that_follows_it(shop):
    make_absence(shop.ali, at("10:00"), at("11:00"))
    make_appointment(shop.ali, shop.skin_fade, at("11:00"))  # ends 11:30

    assert estimate_for(shop, shop.ali, shop.skin_fade, at("10:10")) == at("11:30")


# --- The queue only shows today's Walk-ins ------------------------------------------------------


def test_the_queue_lists_only_waiting_walk_ins(shop):
    make_walk_in(shop.ali, shop.skin_fade, name="Waiting", added_at=at("10:00"))
    make_walk_in(
        shop.ali, shop.skin_fade, name="Served", state="IN_THE_CHAIR", added_at=at("10:00")
    )
    make_walk_in(shop.ali, shop.skin_fade, name="Done", state="COMPLETED", added_at=at("10:00"))
    make_walk_in(shop.ali, shop.skin_fade, name="Gone", state="LEFT", added_at=at("10:00"))

    assert order(wi.waiting(now=at("10:30"))) == ["Waiting"]
