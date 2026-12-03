"""Staff-entered Appointments (spec section 6; examples 17, 18 and 21).

Staff may break any rule except double booking, and get a warning naming each rule broken.
"""

import datetime
from decimal import Decimal

import pytest

from barber.booking.tests.factories import (
    make_absence,
    make_appointment,
    make_closure,
)
from barber.booking.tests.helpers import (
    MON,
    NOW,
    SAT,
    TUE,
    WED,
    at,
    av,
    booking,
    rule_names,
)


def staff_book(shop, service, barber, start, now=NOW, note=""):
    return av.book_by_staff(service, barber, start, now=now, note=note)


def warnings_for(shop, service, barber, start, now=NOW):
    return rule_names(staff_book(shop, service, barber, start, now).warnings)


# --- Clean Staff Entries and what gets stored ---------------------------------------------------


def test_a_staff_entry_that_breaks_no_rule_has_no_warnings(shop):
    assert warnings_for(shop, shop.skin_fade, shop.ali, at("10:00")) == set()


def test_a_staff_entry_is_stored_as_a_booked_staff_appointment_with_its_note(shop):
    result = staff_book(shop, shop.skin_fade, shop.ali, at("10:00"), note="Regular, wants #2")
    appointment = result.appointment

    assert appointment.status == booking.Appointment.Status.BOOKED
    assert appointment.source == booking.Appointment.Source.STAFF
    assert appointment.note == "Regular, wants #2"
    assert (appointment.barber, appointment.service) == (shop.ali, shop.skin_fade)
    assert (appointment.starts_at, appointment.ends_at) == (at("10:00"), at("10:30"))


def test_a_staff_entry_copies_the_barbers_own_duration_and_price(shop):
    appointment = staff_book(shop, shop.skin_fade, shop.ben, at("10:00")).appointment

    assert appointment.duration_minutes == 45
    assert appointment.price == Decimal("30.00")
    assert appointment.ends_at == at("10:45")


def test_a_staff_entry_blocks_the_online_slot_it_occupies(shop):
    staff_book(shop, shop.skin_fade, shop.ali, at("10:00"))

    assert at("10:00") not in av.slots(shop.skin_fade, MON, barber=shop.ali, now=NOW)


# --- Staff-entry-only Services (example 17) -----------------------------------------------------


def test_staff_can_enter_a_staff_entry_only_service_without_any_warning(shop):
    """Example 17: Colour, 90 minutes, Ali at 10:00."""
    result = staff_book(shop, shop.colour, shop.ali, at("10:00"))

    assert result.warnings == set()
    assert result.appointment.ends_at == at("11:30")


# --- One warning per rule -----------------------------------------------------------------------


def test_off_grid_start_warns_about_the_grid(shop):
    assert warnings_for(shop, shop.skin_fade, shop.ali, at("10:10")) == {"GRID"}


def test_start_inside_minimum_notice_warns_about_minimum_notice(shop):
    now = at("10:00")

    assert warnings_for(shop, shop.skin_fade, shop.ali, at("10:30"), now) == {"MINIMUM_NOTICE"}


def test_start_exactly_at_the_minimum_notice_boundary_gives_no_warning(shop):
    assert warnings_for(shop, shop.skin_fade, shop.ali, at("11:30"), at("10:30")) == set()


def test_start_one_slot_before_the_minimum_notice_boundary_warns(shop):
    assert warnings_for(shop, shop.skin_fade, shop.ali, at("11:15"), at("10:20")) == {
        "MINIMUM_NOTICE"
    }


def test_start_beyond_the_booking_horizon_warns_about_the_horizon(shop):
    tuesday_after_horizon = datetime.date(2027, 4, 13)

    assert warnings_for(shop, shop.skin_fade, shop.ali, at("10:00", tuesday_after_horizon)) == {
        "BOOKING_HORIZON"
    }


def test_start_on_the_last_horizon_day_gives_no_warning(shop):
    last_day = datetime.date(2027, 4, 12)

    assert warnings_for(shop, shop.skin_fade, shop.ali, at("10:00", last_day)) == set()


def test_a_day_off_for_the_barber_warns_about_the_rota(shop):
    """Example 21: Ali on Saturday 10:00 is inside the Opening Hours but outside his Rota."""
    assert warnings_for(shop, shop.skin_fade, shop.ali, at("10:00", SAT)) == {"OUTSIDE_ROTA"}


def test_the_saturday_staff_entry_is_still_created(shop):
    """Example 21: allowed, with the warning."""
    result = staff_book(shop, shop.skin_fade, shop.ali, at("10:00", SAT))

    assert result.appointment.pk is not None
    assert result.appointment.starts_at == at("10:00", SAT)


def test_a_staff_entry_inside_the_barbers_break_warns_about_the_rota(shop):
    assert warnings_for(shop, shop.skin_fade, shop.ali, at("14:15")) == {"OUTSIDE_ROTA"}


def test_a_staff_entry_that_runs_into_the_break_warns_about_the_rota(shop):
    assert warnings_for(shop, shop.skin_fade, shop.ali, at("13:45")) == {"OUTSIDE_ROTA"}


def test_a_staff_entry_ending_after_the_rota_but_within_opening_hours_warns_only_about_the_rota(
    shop,
):
    """Ben works until 17:00 and the Shop is open until 19:00: 16:30 + 45 minutes = 17:15."""
    assert warnings_for(shop, shop.skin_fade, shop.ben, at("16:30")) == {"OUTSIDE_ROTA"}


def test_a_staff_entry_that_runs_past_the_rota_and_closing_time_warns_about_both(shop):
    """Ali at 18:45: Skin fade ends 19:15, after his Rota (19:00) and after closing time."""
    assert warnings_for(shop, shop.skin_fade, shop.ali, at("18:45")) == {
        "OUTSIDE_ROTA",
        "OUTSIDE_OPENING_HOURS",
    }


def test_a_staff_entry_starting_at_closing_time_warns_about_opening_hours_as_well_as_the_rota(shop):
    assert warnings_for(shop, shop.skin_fade, shop.ali, at("19:00")) == {
        "OUTSIDE_ROTA",
        "OUTSIDE_OPENING_HOURS",
    }


def test_a_staff_entry_on_a_closed_sunday_warns_about_opening_hours(shop):
    sunday = datetime.date(2027, 3, 14)

    assert "OUTSIDE_OPENING_HOURS" in warnings_for(
        shop, shop.skin_fade, shop.ben, at("10:00", sunday)
    )


def test_a_staff_entry_during_a_closure_warns_about_the_closure(shop):
    make_closure(shop.shop, at("14:00", WED), at("16:00", WED))

    assert warnings_for(shop, shop.skin_fade, shop.ben, at("14:00", WED)) == {"CLOSURE"}


def test_a_staff_entry_that_starts_when_a_closure_ends_gives_no_warning(shop):
    make_closure(shop.shop, at("12:00", WED), at("13:00", WED))

    assert warnings_for(shop, shop.skin_fade, shop.ben, at("13:00", WED)) == set()


def test_a_staff_entry_that_ends_when_a_closure_starts_gives_no_warning(shop):
    make_closure(shop.shop, at("12:00", WED), at("13:00", WED))

    assert warnings_for(shop, shop.skin_fade, shop.ben, at("11:15", WED)) == set()


def test_a_staff_entry_during_the_barbers_absence_warns_about_the_absence(shop):
    make_absence(shop.ben, at("10:00", TUE), at("12:00", TUE))

    assert warnings_for(shop, shop.skin_fade, shop.ben, at("10:30", TUE)) == {"ABSENCE"}


def test_another_barbers_absence_gives_no_warning(shop):
    make_absence(shop.ben, at("10:00", TUE), at("12:00", TUE))

    assert warnings_for(shop, shop.skin_fade, shop.ali, at("10:30", TUE)) == set()


def test_a_staff_entry_inside_the_buffer_warns_about_the_buffer(shop):
    """Example 18: buffer 5, Ali has 10:00-10:30, staff books 10:30."""
    shop.configure(buffer_minutes=5)
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert warnings_for(shop, shop.skin_fade, shop.ali, at("10:30")) == {"BUFFER"}


def test_a_staff_entry_inside_the_buffer_before_a_later_appointment_warns_about_the_buffer(shop):
    shop.configure(buffer_minutes=5)
    make_appointment(shop.ali, shop.skin_fade, at("11:00"))

    assert warnings_for(shop, shop.skin_fade, shop.ali, at("10:30")) == {"BUFFER"}


def test_a_staff_entry_that_leaves_the_full_buffer_gives_no_warning(shop):
    shop.configure(buffer_minutes=5)
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert warnings_for(shop, shop.skin_fade, shop.ali, at("10:45")) == set()


def test_a_service_the_barber_does_not_offer_warns_that_it_is_not_offered(shop):
    """Ali does not offer Beard trim."""
    assert warnings_for(shop, shop.beard_trim, shop.ali, at("10:00")) == {"NOT_OFFERED"}


def test_a_staff_entry_that_breaks_several_rules_names_every_one_of_them(shop):
    """Saturday (outside Ali's Rota), off the grid, and a Service Ali does not offer."""
    assert warnings_for(shop, shop.beard_trim, shop.ali, at("10:10", SAT)) == {
        "OUTSIDE_ROTA",
        "GRID",
        "NOT_OFFERED",
    }


# --- Double booking (example 18) ----------------------------------------------------------------


def test_staff_cannot_start_an_appointment_inside_the_barbers_existing_appointment(shop):
    """Example 18: Ali has 10:00-10:30, staff at 10:15 is rejected."""
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    with pytest.raises(av.DoubleBooking):
        staff_book(shop, shop.skin_fade, shop.ali, at("10:15"))


def test_a_rejected_double_booking_creates_nothing(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    with pytest.raises(av.DoubleBooking):
        staff_book(shop, shop.skin_fade, shop.ali, at("10:15"))

    assert booking.Appointment.objects.count() == 1


def test_staff_can_book_right_after_an_existing_appointment_ends(shop):
    """Example 18: at 10:30 it is allowed (touching is fine)."""
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert warnings_for(shop, shop.skin_fade, shop.ali, at("10:30")) == set()


def test_staff_can_book_so_that_the_new_appointment_ends_when_an_existing_one_starts(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    result = staff_book(shop, shop.skin_fade, shop.ali, at("09:30"))

    assert result.appointment.ends_at == at("10:00")


def test_with_a_buffer_staff_at_10_30_is_allowed_because_the_buffer_is_no_double_booking(shop):
    """Example 18: buffer 5, allowed, with a buffer warning."""
    shop.configure(buffer_minutes=5)
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    result = staff_book(shop, shop.skin_fade, shop.ali, at("10:30"))

    assert rule_names(result.warnings) == {"BUFFER"}
    assert result.appointment.pk is not None


def test_staff_cannot_book_a_long_service_over_a_shorter_existing_appointment(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:30"))

    with pytest.raises(av.DoubleBooking):
        staff_book(shop, shop.colour, shop.ali, at("10:00"))  # 90 minutes covers 10:30


def test_staff_cannot_book_inside_a_longer_existing_appointment(shop):
    make_appointment(shop.ali, shop.colour, at("10:00"))

    with pytest.raises(av.DoubleBooking):
        staff_book(shop, shop.skin_fade, shop.ali, at("10:45"))


def test_staff_cannot_book_the_exact_same_time_twice(shop):
    staff_book(shop, shop.skin_fade, shop.ali, at("10:00"))

    with pytest.raises(av.DoubleBooking):
        staff_book(shop, shop.skin_fade, shop.ali, at("10:00"))


def test_two_barbers_can_have_appointments_at_the_same_time(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert warnings_for(shop, shop.skin_fade, shop.ben, at("10:00")) == set()


def test_a_cancelled_appointment_does_not_cause_a_double_booking(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"), status="CANCELLED")

    assert warnings_for(shop, shop.skin_fade, shop.ali, at("10:00")) == set()


@pytest.mark.parametrize("status", ["COMPLETED", "NO_SHOW"])
def test_completed_and_no_show_appointments_still_count_for_double_booking(shop, status):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"), status=status)

    with pytest.raises(av.DoubleBooking):
        staff_book(shop, shop.skin_fade, shop.ali, at("10:00"))


def test_staff_double_booking_outside_the_rota_is_still_refused(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00", SAT), source="STAFF")

    with pytest.raises(av.DoubleBooking):
        staff_book(shop, shop.skin_fade, shop.ali, at("10:15", SAT))
