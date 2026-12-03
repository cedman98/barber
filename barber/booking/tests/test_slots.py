"""Online Slots for one Barber (spec sections 3 to 5 and examples 1 to 10).

Unless a test says otherwise, now is Mon 2027-03-01 08:00 and the date asked about is Mon
2027-03-08, in the fixture Shop of the spec.
"""

import datetime

import pytest

from barber.booking.tests.factories import (
    ALI_WEEK,
    make_absence,
    make_appointment,
    make_closure,
    make_fixture_shop,
    make_override,
    make_rota,
)
from barber.booking.tests.helpers import (
    BERLIN,
    MON,
    NOW,
    SAT,
    TODAY,
    TUE,
    WED,
    at,
    av,
    clock_range,
    hhmm,
    local,
    shops,
    t,
)
from barber.tenancy.context import shop_context

ALI_SKIN_FADE_MONDAY = clock_range("10:00", "13:30") + clock_range("15:00", "18:30")
BEN_SKIN_FADE_WEEKDAY = clock_range("09:00", "16:15")  # 45 minutes, so 16:15 ends at 17:00


def ali_slots(shop, service=None, day=MON, now=NOW):
    return av.slots(service or shop.skin_fade, day, barber=shop.ali, now=now)


def ben_slots(shop, service=None, day=MON, now=NOW):
    return av.slots(service or shop.skin_fade, day, barber=shop.ben, now=now)


# --- The basic Rota, break and Service duration (examples 1 and 2) ------------------------------


def test_ali_skin_fade_slots_stop_before_the_break_and_before_closing_time(shop):
    """Example 1: not 13:45 (would run into the break) and not 18:45."""
    assert hhmm(ali_slots(shop)) == ALI_SKIN_FADE_MONDAY


def test_ben_skin_fade_uses_his_45_minute_override_so_the_last_slot_is_16_15(shop):
    """Example 2: 16:15 + 45 = 17:00; 16:30 is not a Slot."""
    assert hhmm(ben_slots(shop)) == BEN_SKIN_FADE_WEEKDAY


def test_slots_are_sorted_aware_and_without_duplicates(shop):
    got = av.slots(shop.skin_fade, MON, now=NOW)

    assert got == sorted(set(got))
    assert all(moment.utcoffset() is not None for moment in got)


def test_slots_are_only_offered_on_the_asked_local_date(shop):
    got = ali_slots(shop)

    assert {moment.astimezone(BERLIN).date() for moment in got} == {MON}


def test_a_barber_with_no_rota_that_weekday_has_no_slots(shop):
    """Ali does not work Saturdays."""
    assert ali_slots(shop, day=SAT) == []


def test_nobody_has_slots_on_a_day_the_shop_is_closed(shop):
    sunday = datetime.date(2027, 3, 14)

    assert av.slots(shop.skin_fade, sunday, now=NOW) == []


def test_a_slot_may_end_exactly_when_the_rota_interval_ends(shop):
    got = ali_slots(shop)

    assert "13:30" in hhmm(got)  # ends 14:00, when the morning interval ends
    assert "18:30" in hhmm(got)  # ends 19:00, closing time


# --- Grid (example 3 and the Start-time Grid setting) -------------------------------------------


def test_slots_stay_on_the_clock_grid_when_the_rota_interval_starts_off_grid(shop):
    """Example 3: Ali's Monday interval starts 10:10, so the first Slot is 10:15."""
    week = {**ALI_WEEK, 0: [("10:10", "14:00"), ("15:00", "19:00")]}
    make_rota(shop.ali, week, starts_on=datetime.date(2027, 2, 1))

    got = hhmm(ali_slots(shop))

    assert got[0] == "10:15"
    assert "10:10" not in got


@pytest.mark.parametrize(
    ("grid", "last_start"),
    [(10, "16:10"), (20, "16:00"), (30, "16:00"), (60, "16:00")],
)
def test_slots_follow_the_shops_start_time_grid(shop, grid, last_start):
    shop.configure(slot_grid_minutes=grid)

    assert hhmm(ben_slots(shop)) == clock_range("09:00", last_start, step=grid)


def test_a_20_minute_grid_is_aligned_to_the_clock_not_to_the_rota_start(shop):
    shop.configure(slot_grid_minutes=20)
    week = {**ALI_WEEK, 0: [("10:10", "14:00"), ("15:00", "19:00")]}
    make_rota(shop.ali, week, starts_on=datetime.date(2027, 2, 1))

    assert hhmm(ali_slots(shop))[:3] == ["10:20", "10:40", "11:00"]


# --- Buffer (examples 4 to 6) -------------------------------------------------------------------


def test_buffer_pushes_the_next_slot_after_an_appointment_to_10_45(shop):
    """Example 4: Buffer 5, Ali has 10:00-10:30. 10:30 is not a Slot, 10:45 is."""
    shop.configure(buffer_minutes=5)
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    got = hhmm(ali_slots(shop))

    assert "10:30" not in got
    assert got[0] == "10:45"


def test_buffer_may_run_past_the_end_of_a_rota_interval(shop):
    """Example 4: 13:30 ends exactly at the break, its buffer runs into it, still a Slot."""
    shop.configure(buffer_minutes=5)
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert "13:30" in hhmm(ali_slots(shop))
    assert "18:30" in hhmm(ali_slots(shop))


def test_buffer_before_a_later_appointment_blocks_the_slot_that_ends_just_before_it(shop):
    """Example 5: Buffer 5, Ali has 11:00-11:30. 10:30 would need the buffer until 11:05."""
    shop.configure(buffer_minutes=5)
    make_appointment(shop.ali, shop.skin_fade, at("11:00"))

    got = hhmm(ali_slots(shop))

    assert "10:30" not in got
    assert "10:15" in got


def test_buffer_after_an_appointment_blocks_a_slot_starting_right_after_it(shop):
    shop.configure(buffer_minutes=5)
    make_appointment(shop.ali, shop.skin_fade, at("11:00"))

    got = hhmm(ali_slots(shop))

    assert "11:30" not in got
    assert "11:45" in got


def test_a_cancelled_appointments_buffer_does_not_block_the_slot_after_it(shop):
    """Buffer 5: Ali's cancelled 10:00-10:30 would have ruled out 10:30."""
    shop.configure(buffer_minutes=5)
    make_appointment(shop.ali, shop.skin_fade, at("10:00"), status="CANCELLED")

    got = hhmm(ali_slots(shop))

    assert got[0] == "10:00"
    assert "10:30" in got


def test_a_cancelled_appointments_buffer_does_not_block_the_slot_before_it(shop):
    """Buffer 5: a live 11:00-11:30 would have ruled out 10:30 (its buffer reaches 11:05)."""
    shop.configure(buffer_minutes=5)
    make_appointment(shop.ali, shop.skin_fade, at("11:00"), status="CANCELLED")

    got = hhmm(ali_slots(shop))

    assert "10:30" in got
    assert "11:30" in got


def test_without_a_buffer_a_slot_may_start_exactly_when_an_appointment_ends(shop):
    """Example 6: touching intervals are fine."""
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert "10:30" in hhmm(ali_slots(shop))


def test_without_a_buffer_a_slot_may_end_exactly_when_an_appointment_starts(shop):
    make_appointment(shop.ali, shop.skin_fade, at("11:00"))

    assert "10:30" in hhmm(ali_slots(shop))


def test_buffer_may_run_into_a_closure_that_follows_the_slot(shop):
    """The buffer only separates Appointments; a Closure starting at the slot's end is no clash."""
    shop.configure(buffer_minutes=10)
    make_closure(shop.shop, at("12:00"), at("13:00"))

    assert "11:30" in hhmm(ali_slots(shop))


def test_buffer_may_run_into_an_absence_that_follows_the_slot(shop):
    shop.configure(buffer_minutes=10)
    make_absence(shop.ali, at("12:00"), at("13:00"))

    assert "11:30" in hhmm(ali_slots(shop))


# --- Appointment outcomes and other barbers' time -----------------------------------------------


def test_a_cancelled_appointment_does_not_block_its_time(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"), status="CANCELLED")

    assert "10:00" in hhmm(ali_slots(shop))


@pytest.mark.parametrize("status", ["BOOKED", "COMPLETED", "NO_SHOW"])
def test_booked_completed_and_no_show_appointments_keep_occupying_their_time(shop, status):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"), status=status)

    got = hhmm(ali_slots(shop))

    assert "10:00" not in got
    assert "10:15" not in got


def test_an_appointment_with_another_barber_does_not_block_this_barbers_slot(shop):
    make_appointment(shop.ben, shop.skin_fade, at("10:00"), duration=45)

    assert "10:00" in hhmm(ali_slots(shop))


def test_staff_entered_appointments_block_slots_too(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"), source="STAFF")

    assert "10:00" not in hhmm(ali_slots(shop))


# --- Minimum Notice (example 7) -----------------------------------------------------------------


def test_minimum_notice_makes_alis_earliest_slot_11_30_at_10_20(shop):
    """Example 7: now 10:20 + 60 minutes = 11:20, and the grid gives 11:30."""
    got = hhmm(ali_slots(shop, now=at("10:20")))

    assert got[0] == "11:30"


def test_the_minimum_notice_boundary_itself_is_a_slot(shop):
    """Example 7: now 10:30 + 60 minutes = 11:30 exactly."""
    got = hhmm(ali_slots(shop, now=at("10:30")))

    assert got[0] == "11:30"


def test_one_minute_inside_minimum_notice_is_not_a_slot(shop):
    got = hhmm(ali_slots(shop, now=at("10:31")))

    assert got[0] == "11:45"


def test_todays_first_slot_is_exactly_one_hour_from_now(shop):
    """Now 08:00 on Monday 2027-03-01: Ben's 09:00 is a Slot, Ali's first is 10:00 as usual."""
    assert hhmm(ben_slots(shop, day=TODAY))[0] == "09:00"
    assert hhmm(ali_slots(shop, day=TODAY))[0] == "10:00"


def test_a_day_in_the_past_has_no_slots(shop):
    assert ben_slots(shop, day=datetime.date(2027, 2, 26)) == []


def test_minimum_notice_follows_the_shops_setting(shop):
    shop.configure(minimum_notice_minutes=0)

    assert hhmm(ali_slots(shop, now=at("10:00")))[0] == "10:00"


def test_a_longer_minimum_notice_moves_the_first_slot_later(shop):
    shop.configure(minimum_notice_minutes=120)

    assert hhmm(ali_slots(shop, now=at("08:00")))[0] == "10:00"
    assert hhmm(ali_slots(shop, now=at("08:01")))[0] == "10:15"


# --- Booking Horizon (example 8) ----------------------------------------------------------------


def test_the_last_day_of_the_booking_horizon_has_slots_all_day(shop):
    """Example 8: today 2027-03-01 + 42 days = Mon 2027-04-12."""
    last_day = datetime.date(2027, 4, 12)

    assert hhmm(ben_slots(shop, day=last_day)) == BEN_SKIN_FADE_WEEKDAY
    assert hhmm(ali_slots(shop, day=last_day)) == ALI_SKIN_FADE_MONDAY


def test_the_day_after_the_booking_horizon_has_no_slots(shop):
    """Example 8: Tue 2027-04-13 is beyond the Horizon, although Ali and Ben both work."""
    day_after = datetime.date(2027, 4, 13)

    assert ben_slots(shop, day=day_after) == []
    assert ali_slots(shop, day=day_after) == []


def test_the_horizon_counts_local_days_so_late_evening_now_still_includes_the_last_day(shop):
    late_now = at("23:30", TODAY)

    assert hhmm(ben_slots(shop, day=datetime.date(2027, 4, 12), now=late_now)) != []
    assert ben_slots(shop, day=datetime.date(2027, 4, 13), now=late_now) == []


def test_the_horizon_follows_the_shops_setting(shop):
    shop.configure(booking_horizon_days=7)

    assert ben_slots(shop, day=MON) != []  # 2027-03-08 is exactly 7 days away
    assert ben_slots(shop, day=TUE) == []


# --- Closures (example 9) -----------------------------------------------------------------------


def test_a_closure_from_2pm_to_end_of_day_removes_alis_afternoon_slots(shop):
    """Example 9: Ali's 13:30 Slot ends at 14:00, when the Closure begins, so it stays."""
    make_closure(shop.shop, at("14:00", WED), local(datetime.date(2027, 3, 11), "00:00"))

    assert hhmm(ali_slots(shop, day=WED)) == clock_range("10:00", "13:30")


def test_a_closure_stops_bens_last_skin_fade_slot_at_13_15(shop):
    """Example 9: 13:15 + 45 minutes ends at 14:00; 13:30 would overlap the Closure."""
    make_closure(shop.shop, at("14:00", WED), local(datetime.date(2027, 3, 11), "00:00"))

    assert hhmm(ben_slots(shop, day=WED)) == clock_range("09:00", "13:15")


def test_a_closure_ending_exactly_at_a_slot_start_leaves_that_slot_free(shop):
    make_closure(shop.shop, at("10:00"), at("12:00"))

    assert hhmm(ali_slots(shop))[0] == "12:00"


def test_a_closure_starting_during_a_service_blocks_slots_that_would_run_into_it(shop):
    make_closure(shop.shop, at("11:00"), at("12:10"))

    got = hhmm(ali_slots(shop))

    assert "10:30" in got
    assert "10:45" not in got
    assert "12:00" not in got
    assert "12:15" in got


def test_a_closure_covers_every_barber_of_the_shop(shop):
    make_closure(shop.shop, at("09:00"), at("19:00"))

    assert ali_slots(shop) == []
    assert ben_slots(shop) == []


def test_a_multi_day_closure_removes_the_slots_of_every_day_it_covers(shop):
    make_closure(shop.shop, at("12:00", TUE), at("12:00", datetime.date(2027, 3, 11)))

    assert hhmm(ben_slots(shop, day=TUE)) == clock_range("09:00", "11:15")
    assert ben_slots(shop, day=WED) == []
    assert hhmm(ben_slots(shop, day=datetime.date(2027, 3, 11)))[0] == "12:00"


# --- Absences (example 10) ----------------------------------------------------------------------


def test_an_absence_removes_only_that_barbers_slots_during_it(shop):
    """Example 10: Ben absent Tue 10:00-12:00 gives 09:00, 09:15 and then 12:00 to 16:15."""
    make_absence(shop.ben, at("10:00", TUE), at("12:00", TUE))

    assert hhmm(ben_slots(shop, day=TUE)) == ["09:00", "09:15"] + clock_range("12:00", "16:15")


def test_an_absence_of_one_barber_leaves_the_other_barber_unaffected(shop):
    """Example 10: Ali is unaffected by Ben's Absence."""
    make_absence(shop.ben, at("10:00", TUE), at("12:00", TUE))

    assert hhmm(ali_slots(shop, day=TUE)) == ALI_SKIN_FADE_MONDAY


def test_a_whole_day_absence_leaves_no_slots_that_day(shop):
    make_absence(shop.ali, at("00:00", TUE), at("00:00", WED))

    assert ali_slots(shop, day=TUE) == []
    assert ali_slots(shop, day=WED) != []


def test_an_absence_ending_exactly_at_a_slot_start_leaves_that_slot_free(shop):
    make_absence(shop.ali, at("10:00"), at("12:00"))

    assert hhmm(ali_slots(shop))[:2] == ["12:00", "12:15"]


def test_an_absence_starting_exactly_when_a_slot_ends_leaves_that_slot_free(shop):
    make_absence(shop.ali, at("14:00"), at("19:00"))

    got = hhmm(ali_slots(shop))

    assert "13:30" in got
    assert "13:15" in got
    assert "15:00" not in got


def test_an_absence_starting_during_a_service_blocks_slots_that_would_run_into_it(shop):
    make_absence(shop.ali, at("11:00"), at("12:10"))

    got = hhmm(ali_slots(shop))

    assert "10:30" in got  # ends 11:00, when the Absence begins
    assert "10:45" not in got
    assert "12:00" not in got
    assert "12:15" in got


def test_a_multi_day_absence_removes_the_barbers_slots_on_every_day_it_covers(shop):
    make_absence(shop.ali, at("12:00", TUE), at("12:00", datetime.date(2027, 3, 11)))

    thursday = datetime.date(2027, 3, 11)

    assert hhmm(ali_slots(shop, day=TUE)) == clock_range("10:00", "11:30")
    assert ali_slots(shop, day=WED) == []
    assert hhmm(ali_slots(shop, day=thursday)) == clock_range("12:00", "13:30") + clock_range(
        "15:00", "18:30"
    )


# --- Opening Hours (rule 3) ---------------------------------------------------------------------


def test_slots_never_run_past_opening_hours_even_if_they_were_narrowed_after_the_rota(shop):
    """Ali's Rota says until 19:00 but Monday now closes at 17:00."""
    shops.OpeningHours.objects.filter(weekday=0).update(closes=t("17:00"))

    got = hhmm(ali_slots(shop))

    assert got[-1] == "16:30"


# --- Per-Barber Service terms -------------------------------------------------------------------


def test_a_barber_who_does_not_offer_a_service_has_no_slots_for_it(shop):
    """Ali does not offer Beard trim."""
    assert ali_slots(shop, shop.beard_trim) == []


def test_bens_beard_trim_slots_use_the_services_default_15_minutes(shop):
    assert hhmm(ben_slots(shop, shop.beard_trim)) == clock_range("09:00", "16:45")


def test_a_longer_duration_override_shortens_the_run_of_slots(shop):
    make_override(shop.ali, shop.skin_fade, duration_minutes=60)

    assert hhmm(ali_slots(shop)) == clock_range("10:00", "13:00") + clock_range("15:00", "18:00")


def test_a_duration_override_replaces_the_default_for_that_barber_only(shop):
    shops.BarberServiceOverride.objects.filter(barber=shop.ben, service=shop.skin_fade).update(
        duration_minutes=60
    )

    assert hhmm(ben_slots(shop)) == clock_range("09:00", "16:00")
    assert hhmm(ali_slots(shop)) == ALI_SKIN_FADE_MONDAY


def test_an_override_that_only_sets_the_price_keeps_the_default_duration(shop):
    shops.BarberServiceOverride.objects.filter(barber=shop.ben, service=shop.skin_fade).update(
        duration_minutes=None
    )

    assert hhmm(ben_slots(shop)) == clock_range("09:00", "16:30")  # 30 minutes again


def test_a_barber_switched_to_not_offering_a_service_gets_no_slots_for_it(shop):
    shops.BarberServiceOverride.objects.filter(barber=shop.ben, service=shop.skin_fade).update(
        offered=False
    )

    assert ben_slots(shop) == []
    assert hhmm(ali_slots(shop)) == ALI_SKIN_FADE_MONDAY


# --- Staff-entry-only Services (example 17, online half) ----------------------------------------


def test_a_staff_entry_only_service_has_no_online_slots_for_a_chosen_barber(shop):
    """Example 17: Colour."""
    assert ali_slots(shop, shop.colour) == []
    assert ben_slots(shop, shop.colour) == []


def test_a_staff_entry_only_service_has_no_online_slots_for_any_barber(shop):
    assert av.slots(shop.colour, MON, now=NOW) == []


# --- Rota patterns (example 29) and the leaving date (example 30) -------------------------------


def _new_pattern_from_march_15(shop):
    make_rota(shop.ali, {0: [("12:00", "19:00")]}, starts_on=datetime.date(2027, 3, 15))


def test_a_new_rota_pattern_does_not_change_dates_before_its_start(shop):
    """Example 29: Mon 03-08 still uses the old pattern."""
    _new_pattern_from_march_15(shop)

    assert hhmm(ali_slots(shop)) == ALI_SKIN_FADE_MONDAY


def test_a_new_rota_pattern_applies_from_its_start_date(shop):
    """Example 29: Mon 03-15 uses Mon 12:00-19:00."""
    _new_pattern_from_march_15(shop)

    assert hhmm(ali_slots(shop, day=datetime.date(2027, 3, 15))) == clock_range("12:00", "18:30")


def test_a_new_rota_pattern_replaces_the_whole_week_so_unlisted_weekdays_are_off(shop):
    _new_pattern_from_march_15(shop)

    assert ali_slots(shop, day=datetime.date(2027, 3, 16)) == []


def test_the_pattern_with_the_latest_start_on_or_before_the_date_is_used(shop):
    make_rota(shop.ali, {0: [("11:00", "12:00")]}, starts_on=datetime.date(2027, 3, 15))
    make_rota(shop.ali, {0: [("16:00", "17:00")]}, starts_on=datetime.date(2027, 3, 22))

    assert hhmm(ali_slots(shop, day=datetime.date(2027, 3, 15))) == clock_range("11:00", "11:30")
    assert hhmm(ali_slots(shop, day=datetime.date(2027, 3, 22))) == clock_range("16:00", "16:30")
    assert hhmm(ali_slots(shop, day=datetime.date(2027, 3, 29))) == clock_range("16:00", "16:30")


def test_barber_with_a_leaving_date_gets_no_slots_from_that_date_on(shop):
    """Example 30: leaving 2027-03-20."""
    shop.set_leaving_date(shop.ali, datetime.date(2027, 3, 20))

    assert ali_slots(shop, day=datetime.date(2027, 3, 22)) == []
    assert ali_slots(shop, day=datetime.date(2027, 3, 29)) == []


def test_barber_still_has_slots_on_the_working_day_before_the_leaving_date(shop):
    shop.set_leaving_date(shop.ali, datetime.date(2027, 3, 20))

    assert hhmm(ali_slots(shop, day=datetime.date(2027, 3, 19))) == ALI_SKIN_FADE_MONDAY


def test_the_leaving_date_itself_is_already_without_slots(shop):
    shop.set_leaving_date(shop.ali, datetime.date(2027, 3, 19))  # a Friday, Ali works Fridays

    assert ali_slots(shop, day=datetime.date(2027, 3, 19)) == []
    assert ali_slots(shop, day=datetime.date(2027, 3, 18)) != []


# --- Time zone (section 1) ----------------------------------------------------------------------


def test_slots_are_wall_clock_times_in_the_shops_own_time_zone(shop):
    london = make_fixture_shop(name="Soho Cuts", slug="soho", time_zone="Europe/London")

    with shop_context(london.shop):
        got = av.slots(london.skin_fade, MON, barber=london.ben, now=NOW)

    assert got[0] == datetime.datetime(2027, 3, 8, 9, 0, tzinfo=datetime.UTC)  # 09:00 London
    assert shop.shop.time_zone == "Europe/Berlin"
