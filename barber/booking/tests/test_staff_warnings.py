"""``staff_warnings``: what staff are told before a Staff Entry is saved (docs/specs/counter.md,
section 3; availability spec, section 6).

It reports the same warnings that ``book_by_staff`` would, without saving anything, and refuses
(DoubleBooking) when the Barber already has an Appointment at that time. The Counter Screen uses it
to show the warnings and ask staff to confirm.

Day: Monday 2027-03-08, now is Monday 2027-03-01 08:00 Berlin. Ali's Rota is 10:00-14:00 and
15:00-19:00 and he does not offer Beard trim; Ben's is 09:00-17:00 and his Skin fade takes 45
minutes. Opening Hours are Monday to Saturday 09:00-19:00. Grid 15, Minimum Notice 60, Horizon 42.
"""

import datetime

import pytest

from barber.booking.tests.factories import make_absence, make_appointment, make_closure
from barber.booking.tests.helpers import NOW, at, av, booking, local, rule_names

SECOND = datetime.timedelta(seconds=1)


def warnings(service, barber, start, now=NOW, ignoring=None):
    return rule_names(av.staff_warnings(service, barber, start, now=now, ignoring=ignoring))


def count():
    return booking.Appointment.objects.count()


# --- The warnings, one rule at a time -------------------------------------------------------------


def _closure(shop):
    make_closure(shop.shop, at("10:00"), at("11:00"))


def _absence(shop):
    make_absence(shop.ali, at("10:00"), at("11:00"))


def _buffer(shop):
    shop.configure(buffer_minutes=10)
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))


def _nothing(shop):
    pass


# (id, service, barber, start, setup, now, the rules that must be reported)
SCENARIOS = [
    ("clean", "skin_fade", "ali", at("10:00"), _nothing, NOW, set()),
    ("grid", "skin_fade", "ali", at("10:10"), _nothing, NOW, {"GRID"}),
    (
        "minimum_notice",
        "skin_fade",
        "ali",
        at("10:00"),
        _nothing,
        at("09:30"),
        {"MINIMUM_NOTICE"},
    ),
    ("outside_rota", "skin_fade", "ali", at("14:15"), _nothing, NOW, {"OUTSIDE_ROTA"}),
    (
        "outside_rota_and_opening_hours",
        "skin_fade",
        "ben",
        at("08:30"),
        _nothing,
        NOW,
        {"OUTSIDE_ROTA", "OUTSIDE_OPENING_HOURS"},
    ),
    (
        "booking_horizon",
        "skin_fade",
        "ali",
        local(datetime.date(2027, 4, 13), "10:00"),
        _nothing,
        NOW,
        {"BOOKING_HORIZON"},
    ),
    ("closure", "skin_fade", "ali", at("10:00"), _closure, NOW, {"CLOSURE"}),
    ("absence", "skin_fade", "ali", at("10:00"), _absence, NOW, {"ABSENCE"}),
    ("not_offered", "beard_trim", "ali", at("10:00"), _nothing, NOW, {"NOT_OFFERED"}),
    ("buffer", "skin_fade", "ali", at("10:30"), _buffer, NOW, {"BUFFER"}),
    (
        "several_at_once",
        "beard_trim",
        "ali",
        at("10:10"),
        _closure,
        at("09:30"),
        {"GRID", "MINIMUM_NOTICE", "CLOSURE", "NOT_OFFERED"},
    ),
]
IDS = [scenario[0] for scenario in SCENARIOS]


@pytest.mark.parametrize(
    ("_id", "service", "barber", "start", "setup", "now", "expected"), SCENARIOS, ids=IDS
)
def test_staff_see_a_warning_for_each_rule_the_entry_would_break(
    shop, _id, service, barber, start, setup, now, expected
):
    setup(shop)

    assert warnings(getattr(shop, service), getattr(shop, barber), start, now=now) == expected


@pytest.mark.parametrize(
    ("_id", "service", "barber", "start", "setup", "now", "expected"), SCENARIOS, ids=IDS
)
def test_the_warnings_shown_are_the_ones_saving_the_entry_would_give_and_nothing_is_saved(
    shop, _id, service, barber, start, setup, now, expected
):
    setup(shop)
    before = count()

    shown = warnings(getattr(shop, service), getattr(shop, barber), start, now=now)

    assert count() == before
    saved = av.book_by_staff(getattr(shop, service), getattr(shop, barber), start, now=now)
    assert rule_names(saved.warnings) == shown


def test_the_warnings_are_a_set_of_rules(shop):
    result = av.staff_warnings(shop.skin_fade, shop.ali, at("10:10"), now=NOW)

    assert isinstance(result, set)
    assert result == {av.Rule.GRID}


def test_a_barbers_own_duration_decides_whether_the_entry_fits_the_rota(shop):
    # Ben's Skin fade takes 45 minutes: 16:30 runs to 17:15, past his Rota; Ali's 30 would fit.
    assert warnings(shop.skin_fade, shop.ben, at("16:30")) == {"OUTSIDE_ROTA"}
    assert warnings(shop.skin_fade, shop.ben, at("16:15")) == set()


def test_the_last_start_that_ends_exactly_at_the_end_of_the_rota_has_no_warning(shop):
    assert warnings(shop.skin_fade, shop.ali, at("18:30")) == set()
    assert warnings(shop.skin_fade, shop.ali, at("18:45")) == {
        "OUTSIDE_ROTA",
        "OUTSIDE_OPENING_HOURS",
    }


def test_an_entry_that_ends_exactly_when_a_closure_starts_has_no_warning(shop):
    make_closure(shop.shop, at("10:30"), at("11:30"))

    assert warnings(shop.skin_fade, shop.ali, at("10:00")) == set()
    assert warnings(shop.skin_fade, shop.ali, at("10:15")) == {"CLOSURE"}


def test_the_minimum_notice_is_met_exactly_one_hour_ahead(shop):
    assert warnings(shop.skin_fade, shop.ali, at("10:00"), now=at("09:00")) == set()
    assert warnings(shop.skin_fade, shop.ali, at("10:00"), now=at("09:00") + SECOND) == {
        "MINIMUM_NOTICE"
    }


# --- Double booking is never confirmable ----------------------------------------------------------


def test_a_time_inside_another_appointment_of_the_barber_is_a_double_booking(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    with pytest.raises(av.DoubleBooking):
        av.staff_warnings(shop.skin_fade, shop.ali, at("10:15"), now=NOW)


def test_an_entry_that_runs_into_the_start_of_another_appointment_is_a_double_booking(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    with pytest.raises(av.DoubleBooking):
        av.staff_warnings(shop.skin_fade, shop.ali, at("09:45"), now=NOW)


def test_an_entry_that_starts_exactly_when_another_ends_is_not_a_double_booking(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert warnings(shop.skin_fade, shop.ali, at("10:30")) == set()


def test_an_entry_that_ends_exactly_when_another_starts_is_not_a_double_booking(shop):
    make_appointment(shop.ben, shop.skin_fade, at("10:00"), duration=45)

    assert warnings(shop.skin_fade, shop.ben, at("09:15")) == set()  # 45 minutes, ends 10:00


def test_the_barbers_own_duration_is_used_to_find_a_double_booking(shop):
    make_appointment(shop.ben, shop.skin_fade, at("10:00"), duration=45)

    with pytest.raises(av.DoubleBooking):
        av.staff_warnings(shop.skin_fade, shop.ben, at("09:30"), now=NOW)  # runs to 10:15


def test_a_cancelled_appointment_does_not_block_the_time(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"), status="CANCELLED")

    assert warnings(shop.skin_fade, shop.ali, at("10:00")) == set()


@pytest.mark.parametrize("outcome", ["COMPLETED", "NO_SHOW"])
def test_an_appointment_with_an_outcome_still_blocks_its_time(shop, outcome):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"), status=outcome)

    with pytest.raises(av.DoubleBooking):
        av.staff_warnings(shop.skin_fade, shop.ali, at("10:00"), now=NOW)


def test_another_barbers_appointment_does_not_block_the_time(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert warnings(shop.skin_fade, shop.ben, at("10:00")) == set()


def test_a_double_booking_is_refused_even_when_other_rules_are_broken_too(shop):
    make_appointment(shop.ali, shop.skin_fade, at("14:15"))

    with pytest.raises(av.DoubleBooking):
        av.staff_warnings(shop.skin_fade, shop.ali, at("14:15"), now=NOW)  # outside the Rota too


def test_checking_a_double_booking_saves_nothing_and_changes_nothing(shop):
    existing = make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    with pytest.raises(av.DoubleBooking):
        av.staff_warnings(shop.skin_fade, shop.ali, at("10:15"), now=NOW)

    existing.refresh_from_db()
    assert count() == 1
    assert (existing.starts_at, existing.status) == (at("10:00"), booking.Appointment.Status.BOOKED)


# --- Rescheduling: ignoring the Appointment being moved -------------------------------------------


def test_the_appointment_being_moved_does_not_block_its_own_new_time(shop):
    moving = make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert warnings(shop.skin_fade, shop.ali, at("10:15"), ignoring=moving) == set()


def test_the_appointment_being_moved_does_not_cause_a_buffer_warning_either(shop):
    shop.configure(buffer_minutes=10)
    moving = make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert warnings(shop.skin_fade, shop.ali, at("10:30"), ignoring=moving) == set()
    assert warnings(shop.skin_fade, shop.ali, at("10:30")) == {"BUFFER"}


def test_the_appointment_being_moved_keeps_its_booked_duration_when_checking_for_a_double_booking(
    shop,
):
    # Booked for 60 minutes although a Skin fade now takes 30: moved to 10:30 it runs to 11:30.
    moving = make_appointment(shop.ali, shop.skin_fade, at("10:00"), duration=60)
    make_appointment(shop.ali, shop.beard_trim, at("11:15"))

    with pytest.raises(av.DoubleBooking):
        av.staff_warnings(shop.skin_fade, shop.ali, at("10:30"), now=NOW, ignoring=moving)


def test_the_appointment_being_moved_keeps_its_booked_duration_when_checking_the_rota(shop):
    # Ali's morning Rota ends at 14:00: 60 minutes from 13:15 end at 14:15, 30 minutes would not.
    moving = make_appointment(shop.ali, shop.skin_fade, at("10:00"), duration=60)

    assert warnings(shop.skin_fade, shop.ali, at("13:15"), ignoring=moving) == {"OUTSIDE_ROTA"}
    assert warnings(shop.skin_fade, shop.ali, at("13:00"), ignoring=moving) == set()


def test_a_shorter_booked_duration_is_also_kept_when_the_appointment_is_moved(shop):
    # Booked for 15 minutes: from 13:45 it ends exactly at 14:00; a 30-minute Skin fade would not.
    moving = make_appointment(shop.ali, shop.skin_fade, at("10:00"), duration=15)

    assert warnings(shop.skin_fade, shop.ali, at("13:45"), ignoring=moving) == set()


def test_without_ignoring_an_appointment_the_services_current_duration_is_used(shop):
    assert warnings(shop.skin_fade, shop.ali, at("13:45")) == {"OUTSIDE_ROTA"}


def test_ignoring_one_appointment_does_not_ignore_the_others(shop):
    moving = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_appointment(shop.ali, shop.skin_fade, at("10:45"))

    with pytest.raises(av.DoubleBooking):
        av.staff_warnings(shop.skin_fade, shop.ali, at("10:30"), now=NOW, ignoring=moving)


def test_ignoring_an_appointment_changes_nothing_about_it(shop):
    moving = make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    av.staff_warnings(shop.skin_fade, shop.ali, at("10:15"), now=NOW, ignoring=moving)

    moving.refresh_from_db()
    assert (moving.starts_at, moving.status) == (at("10:00"), booking.Appointment.Status.BOOKED)


# --- Time zone, tenants, naive datetimes ----------------------------------------------------------


def test_the_hour_that_is_skipped_when_the_clocks_go_forward_counts_as_real_time(dst_shop):
    sunday = datetime.date(2027, 3, 28)  # Rota 01:00-04:00 local: only two real hours
    now = local(datetime.date(2027, 3, 20), "08:00")

    inside = av.staff_warnings(dst_shop.service, dst_shop.barber, local(sunday, "01:30"), now=now)
    # 03:30 summer time + 60 minutes ends 04:30, past the Rota.
    past = av.staff_warnings(dst_shop.service, dst_shop.barber, local(sunday, "03:30"), now=now)

    assert rule_names(inside) == set()
    assert rule_names(past) == {"OUTSIDE_ROTA"}


def test_another_shops_appointment_at_the_same_time_is_no_double_booking(shop, other_shop):
    make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00"))

    assert warnings(shop.skin_fade, shop.ali, at("10:00")) == set()


def test_another_shops_barber_is_refused(shop, other_shop):
    with pytest.raises(av.WrongShop):
        av.staff_warnings(shop.skin_fade, other_shop.ali, at("10:00"), now=NOW)


def test_another_shops_service_is_refused(shop, other_shop):
    with pytest.raises(av.WrongShop):
        av.staff_warnings(other_shop.skin_fade, shop.ali, at("10:00"), now=NOW)


def test_another_shops_appointment_cannot_be_ignored(shop, other_shop):
    foreign = make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00"))

    with pytest.raises(av.WrongShop):
        av.staff_warnings(shop.skin_fade, shop.ali, at("10:00"), now=NOW, ignoring=foreign)


def test_a_naive_now_is_refused(shop):
    with pytest.raises(ValueError):
        av.staff_warnings(
            shop.skin_fade, shop.ali, at("10:00"), now=datetime.datetime(2027, 3, 1, 8, 0)
        )


def test_a_naive_start_is_refused(shop):
    with pytest.raises(ValueError):
        av.staff_warnings(shop.skin_fade, shop.ali, datetime.datetime(2027, 3, 8, 10, 0), now=NOW)
